"""Contract tests for the standalone durable Telegram Web runner.

No Telegram account, no network and no Playwright: the protocol service, the
runtime guards, identity comparison, failure taxonomy and profile rules are
exercised through fakes.  A live smoke path exists behind
``TELEGRAM_E2E_BROWSER_SMOKE=1`` and is skipped by default.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import time
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from tools.telegram_e2e import browser_auth
from config.test_environment import TEST_CHAT_WEB_PEER_ID
from tools.telegram_e2e.browser import (
    DEFAULT_BROWSER_PROFILE_DIR,
    E2E_HOME,
    BrowserLaunch,
)
from tools.telegram_e2e.browser_auth import (
    AUTHENTICATED,
    FRESH_CONTEXT,
    LOGIN_REQUIRED,
    PERSISTED_PROFILE,
    SERVER_REVOKED,
    PageState,
)
from tools.telegram_e2e.attach import (
    BROWSER_NOT_RUNNING,
    FOREIGN_ORIGIN,
    MODE_ATTACH,
    NEXT_START_SHORTCUT,
)
from tools.telegram_e2e.browser_gateway import (
    BrowserGatewayConfig,
    BrowserGatewayService,
    BrowserRuntime,
    _handle_client,
    map_error,
    resolve_config,
)
from tools.telegram_e2e.browser_guards import (
    NOT_SIGNED_IN,
    PROFILE_MISSING,
    SECURITY_NOTICE,
    TRANSPORT_UNAVAILABLE,
    assert_action_allowed,
    assert_allowed_chat,
    assert_allowed_navigation,
    assert_scenario_allowed,
    allowed_chat_ids,
    classify_auth_failure,
    classify_transport_exception,
    is_transport_exception,
)
from tools.telegram_e2e.browser_identity import (
    EXPECTED_USER_ID,
    EXPECTED_USERNAME,
    MISMATCH,
    UNVERIFIED,
    VERIFIED,
    WebIdentity,
    compare_identity,
    parse_identity_payload,
    require_verified,
)
from tools.telegram_e2e.errors import (
    BrowserAttachConfigError,
    BrowserAttachError,
    BrowserIdentityMismatch,
    BrowserIdentityUnverified,
    BrowserNotSignedIn,
    BrowserProfileMissing,
    BrowserSessionRevoked,
    BrowserTransportUnavailable,
    BrowserUiError,
    BrowserUnavailable,
    ForbiddenAction,
    PollRevoteNotAllowed,
    ForbiddenNavigation,
    GatewayUnavailable,
    SafetyError,
    ScenarioError,
    TransportRetired,
)
from tools.telegram_e2e.protocol import (
    NOT_AUTHORIZED,
    SAFETY_ERROR,
    SESSION_REVOKED,
    NETWORK_UNAVAILABLE,
    Request,
    Response,
    decode_response,
    encode_request,
    parse_request,
)
from tools.telegram_e2e.runner import MessageRecord
from tools.telegram_e2e.safety import TEST_CHAT_ID, TEST_CHAT_TITLE
from tools.telegram_e2e.telegram_web import (
    ALERT_POPUP_SELECTOR,
    ATTACH_BUTTON_SELECTORS,
    COMPOSER_SELECTORS,
    CONFIRM_DIALOG_SELECTORS,
    DeleteOutcome,
    MEDIA_CAPTION_SELECTORS,
    MEDIA_CONFIRM_SELECTORS,
    MEDIA_EDITOR_SELECTORS,
    MENU_ITEM_SELECTORS,
    POLL_SELECTED_SELECTORS,
    POLL_SUBMIT_SELECTORS,
    TelegramWebPage,
)


def _workspace_profile(name: str) -> Path:
    # Must be outside the repository and outside temp to satisfy the guard.
    return DEFAULT_BROWSER_PROFILE_DIR.parent / f"test-browser-runner-{name}-{uuid.uuid4().hex}"


def _config(profile: Path, tmp_path: Path) -> BrowserGatewayConfig:
    return BrowserGatewayConfig(
        profile_dir=profile,
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screenshots",
        lock_path=tmp_path / "runner.lock",
        tcp_host="127.0.0.1",
        tcp_port=0,
    )


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeAdapter:
    def __init__(self, state: PageState, identity: dict | None = None):
        self.state = state
        self.identity = identity if identity is not None else {}
        self.open_chat_calls: list[int] = []
        self.raise_on_snapshot: BaseException | None = None
        self.snapshot_failures = 0

    async def snapshot(self) -> PageState:
        if self.snapshot_failures > 0:
            self.snapshot_failures -= 1
            raise TimeoutError("page closed")
        if self.raise_on_snapshot is not None:
            raise self.raise_on_snapshot
        return self.state

    async def read_identity(self) -> dict:
        return self.identity

    async def open_chat(self, chat_id: int) -> None:
        self.open_chat_calls.append(chat_id)


class FakeSession:
    def __init__(self):
        self.closed = False

    def is_alive(self) -> bool:
        return not self.closed

    async def close(self) -> None:
        self.closed = True


class RecoveringAdapter(FakeAdapter):
    """Attach page that starts on the chat list and opens after N open_chat calls."""

    def __init__(
        self,
        *,
        recovered_state: PageState,
        identity: dict | None = None,
        recover_on: int = 2,
    ):
        super().__init__(
            PageState(
                url="https://web.telegram.org/k/",
                has_composer=False,
                chat_title=None,
                ui_variant="k",
                profile_persistence=PERSISTED_PROFILE,
            ),
            identity,
        )
        self.recovered_state = recovered_state
        self.recover_on = recover_on
        self.open_calls: list[int] = []
        self.wait_calls: list[int | None] = []

    async def open_chat(self, chat_id: int) -> None:
        self.open_calls.append(chat_id)
        if len(self.open_calls) >= self.recover_on:
            self.state = self.recovered_state

    async def wait_for_chat_surface(self, timeout_ms: int | None = None) -> bool:
        self.wait_calls.append(timeout_ms)
        return self.state is self.recovered_state


class FakeRunner:
    def __init__(self, adapter: FakeAdapter):
        self.page = adapter
        self.authentication = None
        self.chat_title = None
        self.calls: list[tuple] = []
        self.fail_open: BaseException | None = None
        self.messages: list[dict] = []

    async def open(self):
        self.calls.append(("open",))
        if self.fail_open is not None:
            raise self.fail_open
        report = browser_auth.classify_auth(await self.page.snapshot())
        if report.state != AUTHENTICATED:
            from tools.telegram_e2e.errors import BrowserLoginRequired

            raise BrowserLoginRequired("not signed in")
        self.authentication = report
        title = (await self.page.snapshot()).chat_title
        self.chat_title = title.strip().splitlines()[0] if title else None
        return self

    async def read_identity(self):
        return parse_identity_payload(await self.page.read_identity())

    async def send_text(self, text, *, reply_to=None, **kwargs):
        self.calls.append(("send_text", text, reply_to))
        record = MessageRecord(101, None, "text", text, None, TEST_CHAT_ID)
        return record

    async def send_photo(self, path, *, caption=None, reply_to=None, **kwargs):
        self.calls.append(("send_photo", str(path), caption, reply_to))
        return MessageRecord(102, None, "photo", caption, None, TEST_CHAT_ID)

    async def send_album(self, paths, *, caption=None, reply_to=None):
        self.calls.append(("send_album", tuple(str(p) for p in paths), caption))
        return [
            MessageRecord(103, None, "photo", caption, None, TEST_CHAT_ID)
            for _ in paths
        ]

    async def reply_to(self, message_id, *, text=None, photo=None, caption=None, **kwargs):
        self.calls.append(("reply_to", message_id, text, photo))
        return MessageRecord(104, None, "text", text, None, TEST_CHAT_ID)

    async def get_messages(self, *, limit=50, ids=None, search=None):
        self.calls.append(("get_messages", limit, ids, search))
        return [
            MessageRecord(10, None, "text", "answer", None, TEST_CHAT_ID)
        ]

    async def wait_for_message(self, **kwargs):
        self.calls.append(("wait_for_message", kwargs))
        return MessageRecord(11, None, "text", "answer", None, TEST_CHAT_ID)

    async def click_inline_button(self, message_id, button_index=0, button_text=None):
        self.calls.append(("click", message_id, button_index, button_text))
        return {
            "message_id": message_id,
            "button_index": button_index,
            "button_text": button_text,
            "clicked": True,
        }

    async def vote_poll(self, message_id, options):
        self.calls.append(("vote", message_id, tuple(options)))
        return {"message_id": message_id, "options": list(options), "voted": True}

    async def retract_vote(self, message_id):
        self.calls.append(("retract", message_id))
        return {"message_id": message_id, "retracted": True, "verified": True}

    async def delete_own_messages(self, ids, **kwargs):
        self.calls.append(("delete", tuple(ids), dict(kwargs)))
        return DeleteOutcome(deleted=list(ids))

    async def own_message_ids(self, limit=20):
        self.calls.append(("own_message_ids", limit))
        return [1]

    async def delete_last_own(self, limit=20, **kwargs):
        self.calls.append(("delete_last", limit, dict(kwargs)))
        return DeleteOutcome(deleted=[1])

    async def capture_failure_screenshot(self, label):
        return "/outside/repo/shot.png"


def _authenticated_state(title: str = TEST_CHAT_TITLE) -> PageState:
    return PageState(
        url="https://web.telegram.org/a/",
        has_composer=True,
        chat_title=title,
        ui_variant="a",
        storage_present=True,
        profile_persistence=PERSISTED_PROFILE,
        peer_id=TEST_CHAT_WEB_PEER_ID,
    )


def _login_state(*, persisted: bool) -> PageState:
    return PageState(
        url="https://web.telegram.org/a/",
        has_qr=True,
        profile_persistence=PERSISTED_PROFILE if persisted else FRESH_CONTEXT,
        storage_present=persisted,
    )


def _identity(user_id: int = EXPECTED_USER_ID, username: str = EXPECTED_USERNAME) -> dict:
    return {
        "userId": user_id,
        "username": username,
        "source": "tt-global-state",
    }


def _runtime(
    profile: Path,
    tmp_path: Path,
    adapter: FakeAdapter,
    *,
    session: FakeSession | None = None,
) -> tuple[BrowserRuntime, FakeRunner, FakeSession]:
    runner = FakeRunner(adapter)
    live_session = session or FakeSession()

    async def factory():
        return runner, live_session

    runtime = BrowserRuntime(
        _config(profile, tmp_path), runner_factory=factory
    )
    return runtime, runner, live_session


# ---------------------------------------------------------------------------
# Navigation / action guards
# ---------------------------------------------------------------------------


def test_navigation_allows_only_canonical_telegram_web_chat():
    assert assert_allowed_navigation("") == ""
    assert assert_allowed_navigation("about:blank") == "about:blank"
    assert assert_allowed_navigation(
        f"https://web.telegram.org/a/#{TEST_CHAT_ID}"
    )
    assert assert_allowed_navigation("https://web.telegram.org/k/")

    for bad in (
        "https://web.telegram.org/a/#/settings",
        "https://web.telegram.org/a/settings",
        "https://web.telegram.org/a/#/login",
        "https://web.telegram.org/z/",
        "https://example.com/a/",
        "http://web.telegram.org/a/",
        "https://web.telegram.org/a/?token=secret",
        "https://web.telegram.org/a/#?tgaddr=secret",
        "https://user:pass@web.telegram.org/a/",
    ):
        with pytest.raises(ForbiddenNavigation):
            assert_allowed_navigation(bad)


def test_scenario_guard_rejects_login_logout_and_administration():
    assert_scenario_allowed({
        "steps": [
            {"action": "send_text", "args": {"text": "hello"}},
            {"action": "wait_for_message", "args": {"timeout": 5}},
        ]
    })
    for action in ("login", "logout", "sign_in", "qr_login", "device_management",
                   "security_settings", "navigate"):
        with pytest.raises(ForbiddenAction):
            assert_scenario_allowed({"steps": [{"action": action, "args": {}}]})
    with pytest.raises(ForbiddenAction):
        assert_scenario_allowed({
            "steps": [{"action": "send_text", "args": {"text": "hi", "url": "x"}}]
        })
    with pytest.raises(ForbiddenAction):
        assert_action_allowed("send_text", {"phone": "123"})
    with pytest.raises(ScenarioError):
        assert_scenario_allowed({"steps": []})
    with pytest.raises(ScenarioError):
        assert_scenario_allowed({
            "steps": [{
                "action": "click_inline_button",
                "args": {"message_id": "$m.message_id", "button_text": "$m.text"},
            }]
        })


def test_failure_taxonomy_distinguishes_profile_missing_and_not_signed_in():
    fresh = classify_auth_failure(
        browser_auth.classify_auth(_login_state(persisted=False)),
        profile_was_persisted=False,
    )
    assert fresh is not None
    assert fresh.reason == PROFILE_MISSING

    persisted = classify_auth_failure(
        browser_auth.classify_auth(_login_state(persisted=True)),
        profile_was_persisted=True,
    )
    assert persisted is not None
    assert persisted.reason == NOT_SIGNED_IN
    assert persisted.detail == "persisted_profile_login_required"

    revoked = classify_auth_failure(
        browser_auth.BrowserAuthReport(
            state=SERVER_REVOKED,
            reason="explicit_auth_key_unregistered",
            ui_variant="a",
            profile_persistence=PERSISTED_PROFILE,
            storage_present=True,
            chat_title_present=False,
            next_action="reauthorize_test_account",
        ),
        profile_was_persisted=True,
    )
    assert revoked is not None
    assert revoked.reason == NOT_SIGNED_IN
    assert revoked.detail == SERVER_REVOKED


def test_network_exception_is_transport_not_logout():
    assert is_transport_exception(TimeoutError("timed out"))
    assert is_transport_exception(asyncio.TimeoutError())
    assert is_transport_exception(OSError("connection reset"))
    assert not is_transport_exception(ValueError("bad request"))


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


def test_identity_parser_reads_web_k_and_web_a_shapes():
    assert parse_identity_payload(_identity()).user_id == EXPECTED_USER_ID
    nested = parse_identity_payload({
        "userId": EXPECTED_USER_ID,
        "username": "LightNight34",
        "source": "tt-global-state",
    })
    assert nested.user_id == EXPECTED_USER_ID

    assert parse_identity_payload(None).user_id is None
    assert parse_identity_payload({"userId": -1}).user_id is None
    assert parse_identity_payload({"userId": True}).user_id is None
    assert parse_identity_payload({"username": "  @LightNight34  "}).username == (
        "LightNight34"
    )
    assert parse_identity_payload({"username": "bad name"}).username is None


def test_identity_comparison_verified_mismatch_and_unverified():
    verified = compare_identity(
        WebIdentity(EXPECTED_USER_ID, EXPECTED_USERNAME, "tt-global-state")
    )
    assert verified.verified is True
    assert verified.reason == VERIFIED
    require_verified(verified)

    mismatch = compare_identity(
        WebIdentity(111, EXPECTED_USERNAME, "tt-global-state")
    )
    assert mismatch.reason == MISMATCH
    with pytest.raises(BrowserIdentityMismatch):
        require_verified(mismatch)

    # The passive LightWorker account (9051401257) must never be accepted as
    # the active voter/sender.
    passive = compare_identity(
        WebIdentity(9051401257, "LightWorker", "tt-global-state")
    )
    assert passive.reason == MISMATCH
    with pytest.raises(BrowserIdentityMismatch):
        require_verified(passive)

    contradictory = compare_identity(
        WebIdentity(EXPECTED_USER_ID, "SomeoneElse", "tt-global-state")
    )
    assert contradictory.reason == MISMATCH

    username_only = compare_identity(
        WebIdentity(None, EXPECTED_USERNAME, "tt-global-state")
    )
    assert username_only.reason != VERIFIED
    with pytest.raises(BrowserIdentityUnverified):
        require_verified(username_only)

    unverified = compare_identity(WebIdentity(None, None, "none"))
    assert unverified.reason == UNVERIFIED
    with pytest.raises(BrowserIdentityUnverified):
        require_verified(unverified)


def test_chat_allowlist_only_canonical_and_configured_test_dialogs(monkeypatch):
    monkeypatch.delenv("ADMINBOT_E2E_ALLOWED_CHAT_IDS", raising=False)
    assert assert_allowed_chat(TEST_CHAT_ID) == TEST_CHAT_ID
    assert allowed_chat_ids() == frozenset({TEST_CHAT_ID})
    for bad in (TEST_CHAT_ID + 1, 123, 0, "not-a-chat"):
        with pytest.raises(SafetyError):
            assert_allowed_chat(bad)
    with pytest.raises(SafetyError):
        assert_allowed_chat(5778012842)  # raw MTProto peer id

    monkeypatch.setenv(
        "ADMINBOT_E2E_ALLOWED_CHAT_IDS", f"{TEST_CHAT_ID + 5},5778012842,bad"
    )
    assert assert_allowed_chat(TEST_CHAT_ID + 5) == TEST_CHAT_ID + 5
    with pytest.raises(SafetyError):
        assert_allowed_chat(5778012842)  # still rejected even if configured


def test_transport_cause_classification_is_precise():
    class TargetClosedError(Exception):
        pass

    closed = classify_transport_exception(
        TargetClosedError(), phase="snapshot", playwright_available=True
    )
    assert closed.reason == "page_closed"
    loading = classify_transport_exception(
        TimeoutError(), phase="navigate", playwright_available=True
    )
    assert loading.reason == "web_loading"
    missing = classify_transport_exception(
        TimeoutError(), phase="launch", playwright_available=False
    )
    assert missing.reason == "chromium_missing"
    corrupted = classify_transport_exception(
        RuntimeError("launch"), phase="launch", playwright_available=True
    )
    assert corrupted.reason == "profile_corrupted"


def test_identity_report_never_copies_actual_id_or_username():
    payload = json.dumps(
        compare_identity(
            WebIdentity(111, "OtherUser", "tt-global-state")
        ).as_dict()
    )
    assert "111" not in payload
    assert "OtherUser" not in payload
    assert str(EXPECTED_USER_ID) in payload


# ---------------------------------------------------------------------------
# Runtime: profile, auth and identity enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fresh_profile_reports_profile_missing_without_sending(tmp_path):
    profile = _workspace_profile("fresh")
    runtime, runner, _ = _runtime(
        profile, tmp_path, FakeAdapter(_login_state(persisted=False))
    )
    try:
        await runtime.start()
        with pytest.raises(BrowserProfileMissing):
            await runtime.execute("send", {"kind": "text", "text": "hi"})
        assert not [call for call in runner.calls if call[0] == "send_text"]
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_persisted_profile_logged_out_is_not_signed_in(tmp_path):
    profile = _workspace_profile("logged-out")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    runtime, runner, _ = _runtime(
        profile, tmp_path, FakeAdapter(_login_state(persisted=True))
    )
    try:
        await runtime.start()
        with pytest.raises(BrowserNotSignedIn):
            await runtime.execute("send", {"kind": "text", "text": "hi"})
        assert not [call for call in runner.calls if call[0] == "send_text"]
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_network_error_is_transport_unavailable_not_logout(tmp_path):
    profile = _workspace_profile("network")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state())
    adapter.raise_on_snapshot = TimeoutError("navigation timed out")
    runtime, _, _ = _runtime(profile, tmp_path, adapter)
    try:
        await runtime.start()
        probe = await runtime.probe()
        assert probe.state == TRANSPORT_UNAVAILABLE
        with pytest.raises(BrowserTransportUnavailable):
            await runtime.execute("send", {"kind": "text", "text": "hi"})
        with pytest.raises(BrowserTransportUnavailable):
            await runtime.execute("messages", {"limit": 5})
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_runtime_start_missing_chromium_through_wrapped_error(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    class PlaywrightError(RuntimeError):
        pass

    PlaywrightError.__module__ = "playwright._impl._errors"
    cause = PlaywrightError(
        "Executable doesn't exist at C:\\secret\\chromium; run playwright install"
    )
    wrapper = BrowserUnavailable(
        "the browser could not be opened (Error)"
    )
    wrapper.__cause__ = cause

    class FakeSession:
        async def open(self):
            raise wrapper

        async def close(self):
            return None

    monkeypatch.setattr(
        browser_gateway, "BrowserSession", lambda *a, **k: FakeSession()
    )
    profile = _workspace_profile("wrapped-chromium")
    profile.mkdir(parents=True, exist_ok=True)
    runtime = BrowserRuntime(_config(profile, tmp_path))
    try:
        await runtime.start()
        assert runtime.last_failure is not None
        assert runtime.last_failure["reason"] == "chromium_missing"
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_runtime_start_genuine_profile_corruption_stays_corrupted(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    cause = RuntimeError("profile is locked or corrupt")
    wrapper = BrowserUnavailable(
        "the browser could not be opened (RuntimeError)"
    )
    wrapper.__cause__ = cause

    class FakeSession:
        async def open(self):
            raise wrapper

        async def close(self):
            return None

    monkeypatch.setattr(
        browser_gateway, "BrowserSession", lambda *a, **k: FakeSession()
    )
    profile = _workspace_profile("wrapped-corrupt")
    profile.mkdir(parents=True, exist_ok=True)
    runtime = BrowserRuntime(_config(profile, tmp_path))
    try:
        await runtime.start()
        assert runtime.last_failure is not None
        assert runtime.last_failure["reason"] == "profile_corrupted"
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_page_closed_is_recovered_once_before_failing(tmp_path):
    profile = _workspace_profile("recover")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state(), _identity())
    adapter.snapshot_failures = 1
    runtime, _, _ = _runtime(profile, tmp_path, adapter)
    try:
        await runtime.start()
        probe = await runtime.probe()
        assert probe.state == AUTHENTICATED
        assert probe.failure is None
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_identity_mismatch_refuses_send_before_adapter_call(tmp_path):
    profile = _workspace_profile("mismatch")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state(), _identity(user_id=111))
    runtime, runner, _ = _runtime(profile, tmp_path, adapter)
    try:
        await runtime.start()
        with pytest.raises(BrowserIdentityMismatch):
            await runtime.execute("send", {"kind": "text", "text": "hi"})
        assert not [call for call in runner.calls if call[0] == "send_text"]
        status = await runtime.auth_status()
        assert status["page_authenticated"] is True
        assert status["authorized"] is False
        assert status["identity"]["verified"] is False
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_identity_unverified_refuses_send(tmp_path):
    profile = _workspace_profile("unverified")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state(), {})
    runtime, runner, _ = _runtime(profile, tmp_path, adapter)
    try:
        await runtime.start()
        with pytest.raises(BrowserIdentityUnverified):
            await runtime.execute("send", {"kind": "text", "text": "hi"})
        assert not [call for call in runner.calls if call[0] == "send_text"]
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_verified_identity_allows_primitives_and_scenario(tmp_path):
    profile = _workspace_profile("verified")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state(), _identity())
    runtime, runner, _ = _runtime(profile, tmp_path, adapter)
    try:
        await runtime.start()
        sent = await runtime.execute("send", {"kind": "text", "text": "hi"})
        assert sent["message_id"] == 101
        messages = await runtime.execute("messages", {"limit": 5})
        assert messages[0]["message_id"] == 10
        clicked = await runtime.execute(
            "click", {"message_id": 10, "button_index": 0, "button_text": "OK"}
        )
        assert clicked["clicked"] is True
        assert clicked["button_text"] == "OK"
        voted = await runtime.execute(
            "vote", {"message_id": 10, "options": [0]}
        )
        assert voted["voted"] is True
        retracted = await runtime.execute("retract", {"message_id": 10})
        assert retracted["retracted"] is True
        assert ("retract", 10) in runner.calls
        waited = await runtime.execute("wait", {"timeout": 1, "limit": 5})
        assert waited["message_id"] == 11
        cleaned = await runtime.execute("cleanup", {"last": 2})
        assert cleaned == {
            "deleted": [1],
            "not_deleted": [],
            "unknown": [],
            "reloaded": False,
        }
        assert ("own_message_ids", 2) in runner.calls
        assert ("delete", (1,), {"full_wipe": False}) in runner.calls
        cleaned = await runtime.execute(
            "cleanup", {"last": 2, "full_wipe": True}
        )
        assert cleaned["deleted"] == [1]
        assert ("delete", (1,), {"full_wipe": True}) in runner.calls
        scenario = await runtime.execute(
            "scenario",
            {"spec": {"steps": [{"action": "send_text", "args": {"text": "s"}}]}},
        )
        assert scenario["ok"] is True
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_scenario_forbidden_action_rejected_before_auth(tmp_path):
    profile = _workspace_profile("forbidden")
    runtime, runner, _ = _runtime(
        profile, tmp_path, FakeAdapter(_login_state(persisted=False))
    )
    try:
        await runtime.start()
        with pytest.raises(ForbiddenAction):
            await runtime.execute(
                "scenario", {"spec": {"steps": [{"action": "login"}]}}
            )
        assert not runner.calls
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_scenario_never_deletes_product_messages(tmp_path):
    profile = _workspace_profile("forbidden-delete")
    runtime, runner, _ = _runtime(
        profile, tmp_path, FakeAdapter(_login_state(persisted=False))
    )
    try:
        await runtime.start()
        with pytest.raises(ForbiddenAction):
            await runtime.execute(
                "scenario",
                {
                    "spec": {
                        "steps": [
                            {
                                "action": "delete_own_messages",
                                "args": {"message_ids": [1]},
                            }
                        ]
                    }
                },
            )
        assert not runner.calls
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_login_and_navigate_operations_are_retired(tmp_path):
    profile = _workspace_profile("retired-ops")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    runtime, _, _ = _runtime(
        profile, tmp_path, FakeAdapter(_authenticated_state(), _identity())
    )
    try:
        await runtime.start()
        for op in ("login", "navigate"):
            with pytest.raises(TransportRetired):
                await runtime.execute(op, {})
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_service_reports_transport_retired(tmp_path):
    runtime = FakeRuntime()
    runtime.raises["login"] = TransportRetired("Telethon retired")
    service = _service(runtime, tmp_path)
    response = await _call(service, "login", {})
    assert response.ok is False
    assert response.error["code"] == "transport_retired"
    assert response.error["details"]["reason"] == "telethon_retired"


@pytest.mark.asyncio
async def test_member_state_is_explicitly_unsupported(tmp_path):
    profile = _workspace_profile("member")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    runtime, _, _ = _runtime(
        profile, tmp_path, FakeAdapter(_authenticated_state(), _identity())
    )
    try:
        await runtime.start()
        with pytest.raises(BrowserUiError):
            await runtime.execute("member_state", {"user_id": 1})
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)


def test_runtime_refuses_profile_inside_repository(tmp_path):
    inside = Path(__file__).resolve().parents[1] / "browser-profile-test"
    with pytest.raises(SafetyError):
        BrowserRuntime(_config(inside, tmp_path))
    with pytest.raises(SafetyError):
        BrowserRuntime(_config(Path(os.getenv("TEMP", "")), tmp_path))


# ---------------------------------------------------------------------------
# Service: protocol mapping and error taxonomy
# ---------------------------------------------------------------------------


class FakeRuntime:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.raises: dict[str, BaseException] = {}

    async def execute(self, op, args):
        self.calls.append((op, args))
        error = self.raises.get(op)
        if error is not None:
            raise error
        return {"op": op, "args": args}

    def prune_artifacts(self, hours):
        return {"removed_files": 0, "older_than_hours": hours}


def _service(runtime: FakeRuntime, tmp_path: Path) -> BrowserGatewayService:
    return BrowserGatewayService(_config(_workspace_profile("svc"), tmp_path), runtime)


async def _call(service, op, args=None, **kwargs):
    request = parse_request({
        "op": op,
        "args": args or {},
        "owner": kwargs.get("owner"),
        "scenario_token": kwargs.get("scenario_token"),
        "wait_seconds": kwargs.get("wait_seconds", 0),
    })
    return await service.dispatch_async(request)


@pytest.mark.asyncio
async def test_service_maps_supported_operations(tmp_path):
    runtime = FakeRuntime()
    service = _service(runtime, tmp_path)
    cases = [
        ("status", {}),
        ("ping", {}),
        ("auth_status", {}),
        ("messages", {"limit": 5}),
        ("wait", {"timeout": 1}),
        ("send", {"kind": "text", "text": "hi"}),
        ("reply", {"kind": "text", "text": "hi", "message_id": 5}),
        ("upload", {"path": "uploads/a.png"}),
        ("click", {"message_id": 5, "button_index": 0}),
        ("vote", {"message_id": 5, "options": [0]}),
        ("retract", {"message_id": 5}),
        ("scenario", {"spec": {"steps": [{"action": "send_text", "args": {"text": "s"}}]}}),
        ("cleanup", {"last": 2}),
        ("lock_status", {}),
        ("artifacts_cleanup", {"older_than_hours": 1}),
    ]
    for op, args in cases:
        response = await _call(service, op, args)
        assert response.ok is True, (op, response.error)
    assert ("send", {"kind": "text", "text": "hi"}) in runtime.calls


@pytest.mark.asyncio
async def test_service_maps_typed_failures_and_details(tmp_path):
    runtime = FakeRuntime()
    service = _service(runtime, tmp_path)

    runtime.raises["send"] = BrowserNotSignedIn("login screen")
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.ok is False
    assert response.error["code"] == NOT_AUTHORIZED
    assert response.error["details"]["reason"] == NOT_SIGNED_IN

    runtime.raises["send"] = BrowserProfileMissing("no profile")
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.error["code"] == NOT_AUTHORIZED
    assert response.error["details"]["reason"] == PROFILE_MISSING

    runtime.raises["send"] = BrowserTransportUnavailable("browser down")
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.error["code"] == NETWORK_UNAVAILABLE
    assert response.error["details"]["reason"] == TRANSPORT_UNAVAILABLE

    runtime.raises["send"] = BrowserIdentityMismatch("wrong account")
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.error["code"] == SAFETY_ERROR
    assert response.error["details"]["reason"] == "wrong_account"

    runtime.raises["send"] = BrowserSessionRevoked("revoked")
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.error["code"] == SESSION_REVOKED
    assert response.error["details"]["reason"] == "server_revoked"

    runtime.raises["retract"] = PollRevoteNotAllowed(
        "the poll does not offer Retract Vote"
    )
    response = await _call(service, "retract", {"message_id": 5})
    assert response.ok is False
    assert response.error["code"] == "ui_automation_error"
    assert response.error["details"]["reason"] == "revote_not_allowed"


def test_map_error_keeps_existing_codes_and_never_leaks_text():
    code, message, retryable, details = map_error(
        BrowserTransportUnavailable("profile path /secret may be here")
    )
    assert code == NETWORK_UNAVAILABLE
    assert retryable is True
    assert details["reason"] == TRANSPORT_UNAVAILABLE
    assert "/secret" not in message


def test_map_error_classifies_playwright_timeout_and_oserror():
    class PlaywrightTimeout(TimeoutError):
        pass

    PlaywrightTimeout.__module__ = "playwright._impl._errors"
    code, message, retryable, details = map_error(
        PlaywrightTimeout("primitive timed out")
    )
    assert code == NETWORK_UNAVAILABLE
    assert retryable is True
    assert details["reason"] in {"transient_network", "web_loading"}

    code, message, retryable, details = map_error(OSError("connection reset"))
    assert code == NETWORK_UNAVAILABLE
    assert details["reason"] == "transient_network"


def test_missing_chromium_executable_is_not_profile_corrupted():
    class PlaywrightError(RuntimeError):
        pass

    PlaywrightError.__module__ = "playwright._impl._errors"
    exc = PlaywrightError(
        "Executable doesn't exist at C:\\secret\\chromium; run playwright install"
    )
    failure = classify_transport_exception(
        exc, phase="launch", playwright_available=True
    )
    assert failure.reason == "chromium_missing"
    code, message, retryable, details = map_error(exc)
    assert code == NETWORK_UNAVAILABLE
    assert details["reason"] == "chromium_missing"


@pytest.mark.asyncio
async def test_service_framing_roundtrip_and_bad_request(tmp_path):
    runtime = FakeRuntime()
    service = _service(runtime, tmp_path)
    config = service.config

    async def handler(reader, writer):
        await _handle_client(service, config, reader, writer)

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    writer = None
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        request = parse_request(
            {"op": "send", "args": {"kind": "text", "text": "wire"}}
        )
        writer.write(encode_request(request))
        await writer.drain()
        response = decode_response(await asyncio.wait_for(reader.readline(), 5))
        assert response.ok is True

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"{not json}\n")
        await writer.drain()
        broken = decode_response(await asyncio.wait_for(reader.readline(), 5))
        assert broken.ok is False
        assert broken.error["code"] == "bad_request"
    finally:
        if writer is not None:
            writer.close()
            await writer.wait_closed()
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_service_scenario_lock_blocks_other_owner(tmp_path):
    runtime = FakeRuntime()
    service = _service(runtime, tmp_path)
    acquired = await _call(service, "lock_acquire", {"owner": "a", "ttl": 60})
    assert acquired.ok is True
    token = acquired.result["token"]
    blocked = await _call(
        service, "send", {"kind": "text", "text": "x"}, owner="b"
    )
    assert blocked.ok is False
    assert blocked.error["code"] == "busy"
    allowed = await _call(
        service,
        "send",
        {"kind": "text", "text": "x"},
        owner="a",
        scenario_token=token,
    )
    assert allowed.ok is True


# ---------------------------------------------------------------------------
# DOM adapter: poll voting against the real Web K poll structure
# ---------------------------------------------------------------------------


class _EmptyCollection:
    async def count(self) -> int:
        return 0

    def nth(self, index: int):
        return None

    @property
    def first(self):
        return None


class _PresentMarker:
    def __init__(self, page: "VotePage", peer: str | None = None):
        self.page = page
        self.peer = peer

    async def is_visible(self) -> bool:
        return True

    async def get_attribute(self, name: str):
        if name == "data-peer-id" and self.peer is not None:
            return str(self.page.identity["userId"])
        return None


class _PresentCollection:
    def __init__(self, page: "VotePage", peer: str | None = None):
        self.page = page
        self.peer = peer

    async def count(self) -> int:
        return 1

    def nth(self, index: int) -> _PresentMarker:
        return _PresentMarker(self.page, self.peer)

    @property
    def first(self) -> _PresentMarker:
        return _PresentMarker(self.page, self.peer)


class _FakePollMenuItem:
    def __init__(self, page: "VotePage"):
        self.page = page

    async def is_visible(self) -> bool:
        return self.page.menu_open

    async def text_content(self) -> str:
        return "\ue9c7 Retract Vote" if self.page.revote_allowed else "\ue9f1 Pin"

    async def inner_text(self) -> str:
        label = "Retract Vote" if self.page.revote_allowed else "Pin"
        return f"\ue9c7\n{label}"

    async def click(self, **kwargs) -> None:
        self.page.menu_open = False
        if not self.page.revote_allowed:
            return
        self.page.retract_clicks += 1
        self.page.selected = set()
        self.page.submitted = False
        self.page.prior_vote = False


class _FakePollMenuItems:
    def __init__(self, page: "VotePage"):
        self.page = page

    async def count(self) -> int:
        return 1 if self.page.menu_open else 0

    def nth(self, index: int) -> _FakePollMenuItem:
        return _FakePollMenuItem(self.page)

    @property
    def first(self) -> _FakePollMenuItem:
        return _FakePollMenuItem(self.page)


class _PollClickable:
    def __init__(self, page: "PollPage", index: int):
        self.page = page
        self.index = index

    async def get_attribute(self, name: str):
        # The live open-poll clickable area has no modifier class; a closed poll
        # adds ``_pointerDisabled_``.  The fake models the open (enabled) state
        # unless ``pointer_disabled`` is set on the page.
        if name == "class" and getattr(self.page, "pointer_disabled", False):
            return "_clickableArea_us6s0_174 _pointerDisabled_us6s0_559"
        return None

    async def click(self, **kwargs) -> None:
        if getattr(self.page, "click_failures", 0) > 0:
            self.page.click_failures -= 1
            raise TimeoutError("transient click interception")
        if self.page.multiple:
            self.page.selected.add(self.index)
        else:
            self.page.selected = {self.index}
        self.page.option_clicks.append(self.index)


class _PollClickableCollection:
    def __init__(self, page: "PollPage", index: int):
        self.page = page
        self.index = index

    async def count(self) -> int:
        return 1

    @property
    def first(self) -> _PollClickable:
        return _PollClickable(self.page, self.index)


class FakePollOption:
    def __init__(self, page: "PollPage", index: int, label: str):
        self.page = page
        self.index = index
        self.label = label

    async def is_visible(self) -> bool:
        return True

    async def get_attribute(self, name: str):
        if name == "data-poll-option-idx":
            return str(self.index)
        return None

    async def text_content(self) -> str:
        suffix = (
            " 1"
            if self.page.register and self.page.submitted
            and self.index in self.page.selected
            else ""
        )
        return f"{self.label}{suffix}"

    async def inner_text(self) -> str:
        return await self.text_content()

    def locator(self, selector: str):
        if "clickableArea" in selector:
            return _PollClickableCollection(self.page, self.index)
        chosen = (
            self.page.register
            and self.page.submitted
            and self.index in self.page.selected
        )
        if selector in POLL_SELECTED_SELECTORS:
            return _PresentCollection(self.page) if chosen else _EmptyCollection()
        if "data-peer-id" in selector:
            return (
                _PresentCollection(self.page, peer="own")
                if chosen
                else _EmptyCollection()
            )
        return _EmptyCollection()

    async def click(self, **kwargs) -> None:
        if self.page.multiple:
            self.page.selected.add(self.index)
        else:
            self.page.selected = {self.index}
        self.page.option_clicks.append(self.index)


class _PollOptions:
    def __init__(self, page: "PollPage", labels: tuple[str, ...]):
        self.page = page
        self.labels = labels

    async def count(self) -> int:
        return len(self.labels)

    def nth(self, index: int) -> FakePollOption:
        return FakePollOption(self.page, index, self.labels[index])


class _PollSubmitButton:
    def __init__(self, page: "PollPage"):
        self.page = page

    async def is_visible(self) -> bool:
        return True

    async def text_content(self) -> str:
        return "Vote"

    async def inner_text(self) -> str:
        return "Vote"

    async def click(self, **kwargs) -> None:
        self.page.vote_clicks += 1
        self.page.submitted = True


class _PollSubmit:
    def __init__(self, page: "PollPage"):
        self.page = page

    async def count(self) -> int:
        return 1 if self.page.selected else 0

    def nth(self, index: int) -> _PollSubmitButton:
        return _PollSubmitButton(self.page)

    @property
    def first(self) -> _PollSubmitButton:
        return _PollSubmitButton(self.page)


class _PollVoter:
    def __init__(self, page: "PollPage"):
        self.page = page

    async def get_attribute(self, name: str):
        if name == "data-peer-id":
            return str(self.page.identity["userId"])
        return None


class _PollVoters:
    def __init__(self, page: "PollPage", selector: str):
        self.page = page
        self.selector = selector

    async def count(self) -> int:
        if "avatarGroup" not in self.selector:
            return 0
        marked = self.page.prior_vote or (
            self.page.register and self.page.submitted
        )
        return 1 if marked else 0

    def nth(self, index: int) -> _PollVoter:
        return _PollVoter(self.page)


class FakeVoteNode:
    def __init__(self, page: "PollPage"):
        self.page = page

    async def wait_for(self, **kwargs) -> None:
        return None

    def locator(self, selector: str):
        if selector == "[data-poll-option-idx]":
            return _PollOptions(self.page, self.page.labels)
        if selector in POLL_SUBMIT_SELECTORS:
            return _PollSubmit(self.page)
        return _PollVoters(self.page, selector)

    async def click(self, **kwargs) -> None:
        if kwargs.get("button") == "right":
            self.page.menu_open = True
            self.page.menu_opened += 1
            return
        raise AssertionError("only the context menu is opened on the bubble")

    async def dispatch_event(self, event_type: str, init=None) -> None:
        if event_type != "contextmenu":
            raise AssertionError(f"unexpected event {event_type}")
        self.page.menu_open = True
        self.page.menu_opened += 1


class _PinnedPreviewNode:
    """Fake of the pinned-message preview that shares the bubble's data-mid.

    The live Web K chat renders this preview above the history and gives it the
    same ``data-mid`` as the original bubble, but it contains no poll options.
    Selecting it (the old ``_message_selector`` behaviour) reproduces the
    "no poll option at index" defect.
    """

    async def wait_for(self, **kwargs) -> None:
        return None

    async def scroll_into_view_if_needed(self, **kwargs) -> None:
        return None

    def locator(self, selector: str):
        return _EmptyCollection()


class VotePageLocator:
    def __init__(self, page: "VotePage", selector: str):
        self.page = page
        self.selector = selector

    def _is_message_selector(self) -> bool:
        return "data-mid=" in self.selector or "data-message-id=" in self.selector

    def _is_bubble_selector(self) -> bool:
        return self.selector.startswith(
            (".bubble", '[role="article"]')
        )

    async def count(self) -> int:
        if self._is_message_selector():
            return 1
        if self.selector in MENU_ITEM_SELECTORS:
            return 1 if self.page.menu_open else 0
        return 0

    @property
    def first(self):
        if self.selector in MENU_ITEM_SELECTORS:
            return _FakePollMenuItem(self.page)
        if self._is_message_selector() and not self._is_bubble_selector():
            return _PinnedPreviewNode()
        return FakeVoteNode(self.page)

    def nth(self, index: int):
        if self.selector in MENU_ITEM_SELECTORS:
            return _FakePollMenuItem(self.page)
        if self._is_message_selector() and not self._is_bubble_selector():
            return _PinnedPreviewNode()
        return FakeVoteNode(self.page)


class _FakeKeyboard:
    def __init__(self, page: "VotePage"):
        self.page = page

    async def press(self, key: str) -> None:
        if key == "Escape":
            self.page.menu_open = False


class VotePage:
    """Fake matching the live Web K poll DOM captured on 2026-12-04."""

    def __init__(self, labels: tuple[str, ...] = ("ДА-3030", "НЕТ-3030", "МОЖЕТ")):
        self.labels = labels
        self.identity = {
            "userId": 9191771888,
            "username": "LightNight35",
            "source": "user_auth",
        }
        self.option_clicks: list[int] = []
        self.vote_clicks = 0
        self.selected: set[int] = set()
        self.submitted = False
        self.register = True
        self.prior_vote = False
        self.multiple = True
        self.revote_allowed = True
        self.menu_open = False
        self.menu_opened = 0
        self.retract_clicks = 0
        self.pointer_disabled = False
        self.click_failures = 0
        self.keyboard = _FakeKeyboard(self)
        self.url = "https://web.telegram.org/k/#-5778012842"

    def locator(self, selector: str) -> VotePageLocator:
        return VotePageLocator(self, selector)

    async def evaluate(self, script: str):
        return self.identity


@pytest.mark.asyncio
async def test_telegram_web_click_by_text_clicks_exact_label_only():
    class Button:
        def __init__(self, page, label):
            self.page = page
            self.label = label

        async def is_visible(self):
            return True

        async def inner_text(self):
            return self.label

        async def click(self):
            self.page.clicked.append(self.label)

    class Buttons:
        def __init__(self, page, labels):
            self.page = page
            self.labels = list(labels)

        async def count(self):
            return len(self.labels)

        async def evaluate_all(self, expression):
            return [
                {"painted": True, "caption": label}
                for label in self.labels
            ]

        def nth(self, index):
            return Button(self.page, self.labels[index])

    class Node:
        def __init__(self, page):
            self.page = page

        async def wait_for(self, **kwargs):
            return None

        def locator(self, selector):
            return Buttons(self.page, self.page.labels)

    class Page:
        def __init__(self, labels):
            self.labels = labels
            self.clicked = []
            self.url = "https://web.telegram.org/a/"

        def locator(self, selector):
            class Locator:
                def __init__(self, page, selector):
                    self.page = page
                    self.selector = selector

                async def count(self):
                    return 1 if self.selector.startswith("[data-mid") else 0

                @property
                def first(self):
                    return Node(self.page)

                def nth(self, index):
                    return Node(self.page)

            return Locator(self, selector)

    page = Page(["OK", "Cancel"])
    adapter = TelegramWebPage(page, timeout_ms=1)
    await adapter.click_inline_button_by_text(10, "OK")
    assert page.clicked == ["OK"]

    with pytest.raises(BrowserUiError):
        await adapter.click_inline_button_by_text(10, "Nope")

    duplicate = Page(["OK", "OK"])
    adapter = TelegramWebPage(duplicate, timeout_ms=1)
    with pytest.raises(BrowserUiError):
        await adapter.click_inline_button_by_text(10, "OK")
    assert duplicate.clicked == []


class _AlertButton:
    def __init__(self, page: "_AlertPage", label: str):
        self.page = page
        self.label = label

    async def text_content(self) -> str:
        return self.label

    async def inner_text(self) -> str:
        return self.label

    async def click(self, **kwargs) -> None:
        self.page.clicked.append(self.label)
        self.page.alert_visible = False


class _AlertButtons:
    def __init__(self, page: "_AlertPage"):
        self.page = page

    async def count(self) -> int:
        return len(self.page.buttons) if self.page.alert_visible else 0

    def nth(self, index: int) -> _AlertButton:
        return _AlertButton(self.page, self.page.buttons[index])

    @property
    def first(self) -> _AlertButton:
        return _AlertButton(self.page, self.page.buttons[0])


class _AlertContainer:
    def __init__(self, page: "_AlertPage"):
        self.page = page

    async def is_visible(self) -> bool:
        return self.page.alert_visible

    def locator(self, selector: str) -> _AlertButtons:
        return _AlertButtons(self.page)


class _AlertContainers:
    def __init__(self, page: "_AlertPage"):
        self.page = page

    async def count(self) -> int:
        return 1 if self.page.alert_visible else 0

    def nth(self, index: int) -> _AlertContainer:
        return _AlertContainer(self.page)


class _AlertPage:
    """Fake of the one-button ``show_alert`` confirmation popup."""

    def __init__(self, buttons: tuple[str, ...] = ("OK",)):
        self.buttons = buttons
        self.clicked: list[str] = []
        self.alert_visible = True
        self.url = "https://web.telegram.org/k/#-5778012842"

    def locator(self, selector: str):
        if selector == ALERT_POPUP_SELECTOR:
            return _AlertContainers(self)
        class Empty:
            async def count(self) -> int:
                return 0
        return Empty()


@pytest.mark.asyncio
async def test_telegram_web_dismisses_only_a_one_button_ok_alert():
    ok = _AlertPage(buttons=("OK",))
    adapter = TelegramWebPage(ok, timeout_ms=200)
    assert await adapter.dismiss_alert_popup(timeout_ms=200) is True
    assert ok.clicked == ["OK"]
    assert ok.alert_visible is False

    confirm = _AlertPage(buttons=("Delete", "Cancel"))
    adapter = TelegramWebPage(confirm, timeout_ms=200)
    assert await adapter.dismiss_alert_popup(timeout_ms=120) is False
    assert confirm.clicked == []

    unrelated = _AlertPage(buttons=("Закрыть",))
    adapter = TelegramWebPage(unrelated, timeout_ms=200)
    assert await adapter.dismiss_alert_popup(timeout_ms=120) is False
    assert unrelated.clicked == []


class _Composer:
    def __init__(self, page: "_ComposerPage"):
        self.page = page

    async def is_visible(self) -> bool:
        return True

    async def click(self, **kwargs) -> None:
        self.page.composer_clicks += 1
        if (
            self.page.block_first_click
            and self.page.composer_clicks == 1
        ):
            raise TimeoutError("alert popup intercepts pointer events")

    async def fill(self, text: str) -> None:
        self.page.typed.append(text)

    async def press(self, key: str) -> None:
        self.page.pressed.append(key)


class _ComposerLocator:
    def __init__(self, page: "_ComposerPage"):
        self.page = page

    async def count(self) -> int:
        return 1

    def nth(self, index: int) -> _Composer:
        return _Composer(self.page)

    @property
    def first(self) -> _Composer:
        return _Composer(self.page)


class _ComposerPage:
    def __init__(self, *, block_first_click: bool):
        self.block_first_click = block_first_click
        self.composer_clicks = 0
        self.typed: list[str] = []
        self.pressed: list[str] = []
        self.url = "https://web.telegram.org/k/#-5778012842"

    def locator(self, selector: str):
        if selector in COMPOSER_SELECTORS:
            return _ComposerLocator(self)
        class Empty:
            async def count(self) -> int:
                return 0
        return Empty()


@pytest.mark.asyncio
async def test_telegram_web_send_retries_once_after_dismissing_an_alert():
    page = _ComposerPage(block_first_click=True)
    adapter = TelegramWebPage(page, timeout_ms=500)
    dismissals: list[bool] = []

    async def dismiss(*, timeout_ms: int = 1500) -> bool:
        dismissals.append(True)
        return True

    adapter.dismiss_alert_popup = dismiss
    await adapter.send_text("привет")
    assert page.typed == ["привет"]
    assert page.pressed == ["Enter"]
    # The proactive dismiss plus the one retry after the blocked click.
    assert len(dismissals) == 2
    assert page.composer_clicks == 2


@pytest.mark.asyncio
async def test_telegram_web_send_does_not_type_when_the_composer_stays_blocked():
    page = _ComposerPage(block_first_click=True)
    adapter = TelegramWebPage(page, timeout_ms=500)

    async def dismiss(*, timeout_ms: int = 1500) -> bool:
        return False

    adapter.dismiss_alert_popup = dismiss
    with pytest.raises(TimeoutError):
        await adapter.send_text("привет")
    assert page.typed == []
    assert page.composer_clicks == 1


@pytest.mark.asyncio
async def test_telegram_web_vote_clicks_options_without_guessing():
    page = VotePage()
    adapter = TelegramWebPage(page, timeout_ms=400)
    outcome = await adapter.vote_poll(10, [0, 2])
    assert outcome.selected == [0, 2]
    assert outcome.submitted is True
    assert outcome.verified is True
    assert outcome.evidence == "chosen_checkbox"
    assert outcome.changed is False
    assert page.option_clicks == [0, 2]
    assert page.vote_clicks == 1

    page = VotePage(labels=("ДА-3030", "НЕТ-3030"))
    adapter = TelegramWebPage(page, timeout_ms=400)
    with pytest.raises(BrowserUiError):
        await adapter.vote_poll(10, [2])
    assert page.vote_clicks == 0


@pytest.mark.asyncio
async def test_telegram_web_vote_uses_the_poll_bubble_not_the_pinned_preview():
    # A moderation poll is pinned: Web K renders a pinned-message preview above
    # the history that carries the same ``data-mid`` as the bubble but has no
    # poll options.  Option resolution must scope to the bubble; the fake
    # returns an optionless node for a bare ``[data-mid]`` selector.
    page = VotePage()
    adapter = TelegramWebPage(page, timeout_ms=400)
    outcome = await adapter.vote_poll(10, [1])
    assert outcome.verified is True
    assert outcome.selected == [1]
    assert page.option_clicks == [1]


@pytest.mark.asyncio
async def test_telegram_web_vote_refuses_a_closed_poll():
    # A closed poll keeps its options in the DOM but marks the clickable area
    # ``_pointerDisabled_``; clicking would silently do nothing.  The adapter
    # must refuse instead of pretending a vote registered.
    page = VotePage()
    page.pointer_disabled = True
    adapter = TelegramWebPage(page, timeout_ms=200)
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.vote_poll(10, [0])
    assert "closed" in str(excinfo.value)
    assert page.option_clicks == []


@pytest.mark.asyncio
async def test_telegram_web_vote_retries_a_transiently_intercepted_click():
    # Right after the chat opens the message list can still be scrolling; the
    # first click is intercepted.  A bounded retry must recover and register.
    page = VotePage()
    page.click_failures = 2
    adapter = TelegramWebPage(page, timeout_ms=300)
    outcome = await adapter.vote_poll(10, [0])
    assert outcome.verified is True
    assert page.option_clicks == [0]


@pytest.mark.asyncio
async def test_telegram_web_vote_reports_when_the_click_never_lands():
    page = VotePage()
    page.click_failures = 99
    adapter = TelegramWebPage(page, timeout_ms=200)
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.vote_poll(10, [0])
    assert "could not be clicked" in str(excinfo.value)
    assert page.option_clicks == []


@pytest.mark.asyncio
async def test_telegram_web_vote_reports_when_registration_is_not_visible():
    page = VotePage()
    page.register = False
    adapter = TelegramWebPage(page, timeout_ms=200)
    outcome = await adapter.vote_poll(10, [0])
    assert outcome.verified is False
    assert outcome.evidence == "none"
    assert outcome.submitted is True
    assert page.vote_clicks == 1


@pytest.mark.asyncio
async def test_telegram_web_vote_does_not_trust_a_pre_existing_voter_mark():
    # The account already voted: its avatar is visible before this vote, so it
    # cannot prove that the new submission registered.  A change must retract
    # the old vote first; the fake refuses to render the new registration.
    page = VotePage()
    page.prior_vote = True
    page.register = False
    adapter = TelegramWebPage(page, timeout_ms=200)
    outcome = await adapter.vote_poll(10, [1])
    assert outcome.verified is False
    assert outcome.evidence == "none"
    assert page.retract_clicks == 1
    assert outcome.changed is True


@pytest.mark.asyncio
async def test_telegram_web_vote_changes_an_existing_vote_after_retract():
    page = VotePage()
    page.multiple = False
    page.prior_vote = True
    page.selected = {0}
    page.submitted = True
    adapter = TelegramWebPage(page, timeout_ms=400)
    outcome = await adapter.vote_poll(10, [1])
    assert page.retract_clicks == 1
    assert page.menu_opened == 1
    assert page.option_clicks == [1]
    assert page.selected == {1}
    assert outcome.previous == [0]
    assert outcome.selected == [1]
    assert outcome.changed is True
    assert outcome.verified is True
    assert outcome.evidence == "chosen_checkbox"


@pytest.mark.asyncio
async def test_telegram_web_vote_is_a_noop_when_the_same_option_is_requested():
    page = VotePage()
    page.prior_vote = True
    page.selected = {1}
    page.submitted = True
    adapter = TelegramWebPage(page, timeout_ms=400)
    outcome = await adapter.vote_poll(10, [1])
    assert outcome.verified is True
    assert outcome.evidence == "already_voted"
    assert outcome.changed is False
    assert page.menu_opened == 0
    assert page.retract_clicks == 0
    assert page.option_clicks == []


@pytest.mark.asyncio
async def test_telegram_web_vote_refuses_to_change_when_revoting_is_disabled():
    page = VotePage()
    page.prior_vote = True
    page.revote_allowed = False
    page.selected = {0}
    page.submitted = True
    adapter = TelegramWebPage(page, timeout_ms=200)
    with pytest.raises(PollRevoteNotAllowed) as excinfo:
        await adapter.vote_poll(10, [1])
    assert "Retract Vote" in str(excinfo.value)
    assert page.retract_clicks == 0
    assert page.option_clicks == []
    # The refusal must close the context menu it opened.
    assert page.menu_open is False


@pytest.mark.asyncio
async def test_telegram_web_retract_removes_the_current_vote():
    page = VotePage()
    page.prior_vote = True
    page.selected = {2}
    page.submitted = True
    adapter = TelegramWebPage(page, timeout_ms=400)
    outcome = await adapter.retract_vote(10)
    assert page.retract_clicks == 1
    assert page.selected == set()
    assert outcome.retracted is True
    assert outcome.previous == [2]
    assert outcome.verified is True


@pytest.mark.asyncio
async def test_telegram_web_retract_refuses_when_revoting_is_disabled():
    page = VotePage()
    page.prior_vote = True
    page.revote_allowed = False
    adapter = TelegramWebPage(page, timeout_ms=200)
    with pytest.raises(PollRevoteNotAllowed):
        await adapter.retract_vote(10)
    assert page.retract_clicks == 0
    assert page.menu_open is False


@pytest.mark.asyncio
async def test_telegram_web_retract_refuses_a_message_without_poll_options():
    page = VotePage(labels=())
    adapter = TelegramWebPage(page, timeout_ms=200)
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.retract_vote(10)
    assert "no poll options" in str(excinfo.value)
    assert page.menu_opened == 0


@pytest.mark.asyncio
async def test_telegram_web_retract_without_a_vote_is_an_idempotent_noop():
    page = VotePage()
    adapter = TelegramWebPage(page, timeout_ms=200)
    outcome = await adapter.retract_vote(10)
    assert outcome.verified is True
    assert outcome.retracted is False
    assert outcome.evidence == "no_vote"
    assert page.menu_opened == 0


# ---------------------------------------------------------------------------
# Bounded DOM waits (context menu, media editor, delete confirmation)
# ---------------------------------------------------------------------------


class _WaitNode:
    def __init__(
        self, page: "_WaitsPage", *, kind: str, label: str = "", message_id: int = 0
    ):
        self.page = page
        self.kind = kind
        self.label = label
        self.message_id = message_id

    async def wait_for(self, **kwargs) -> None:
        return None

    async def is_visible(self) -> bool:
        return True

    async def inner_text(self) -> str:
        return self.label

    async def text_content(self) -> str:
        return self.label

    async def click(self, **kwargs) -> None:
        if kwargs.get("button") == "right":
            self.page.right_clicks += 1
            if self.page.right_click_raises:
                raise TimeoutError("overlay intercepts the right click")
            if self.kind == "message":
                self.page.current_delete_id = self.message_id
            self.page.menu_open = True
            return
        if self.kind == "attach":
            self.page.attach_clicks += 1
            self.page.menu_open = True
        elif self.kind == "menu":
            self.page.clicks.append(self.label)
            self.page.confirm_open = True
        elif self.kind == "confirm":
            self.page.confirm_clicks += 1
            self.page.confirm_open = False
            message_id = self.page.current_delete_id
            known = any(
                int(item["id"]) == int(message_id)
                for item in self.page.messages
            )
            if self.page.delete_never_removes or not known:
                return
            if self.page.stale_after_delete:
                self.page.pending_removals.add(message_id)
            else:
                self.page.remove_message(message_id)

    async def fill(self, text: str) -> None:
        self.page.captions.append(text)

    async def set_input_files(self, paths) -> None:
        self.page.uploads.append(tuple(str(path) for path in paths))
        self.page.editor_open = True


class _WaitLocator:
    def __init__(self, page: "_WaitsPage", selector: str):
        self.page = page
        self.selector = selector

    async def count(self) -> int:
        page = self.page
        if self.selector.startswith("[data-mid"):
            return 1
        if self.selector in MENU_ITEM_SELECTORS:
            if self.selector == MENU_ITEM_SELECTORS[0]:
                page.menu_polls += 1
            if page.menu_open and page.menu_polls > page.menu_after:
                return len(page.labels)
            return 0
        if "input[type=file]" in self.selector:
            return 1
        if self.selector in ATTACH_BUTTON_SELECTORS:
            return 1 if self.page.attach_supported else 0
        if self.selector in MEDIA_EDITOR_SELECTORS:
            if self.selector == MEDIA_EDITOR_SELECTORS[0]:
                page.editor_polls += 1
            return 1 if page.editor_open and page.editor_polls > page.editor_after else 0
        if self.selector in MEDIA_CAPTION_SELECTORS:
            return 1 if page.caption_box else 0
        if self.selector in MEDIA_CONFIRM_SELECTORS:
            if self.selector == MEDIA_CONFIRM_SELECTORS[0]:
                page.confirm_polls += 1
            return 1 if page.editor_open and page.confirm_polls > page.confirm_after else 0
        if self.selector in CONFIRM_DIALOG_SELECTORS:
            if self.selector == CONFIRM_DIALOG_SELECTORS[0]:
                page.dialog_polls += 1
            return 1 if page.confirm_open and page.dialog_polls > page.confirm_after else 0
        return 0

    def nth(self, index: int) -> _WaitNode:
        page = self.page
        if self.selector.startswith("[data-mid"):
            match = re.search(r'data-mid="(\d+)"', self.selector)
            message_id = int(match.group(1)) if match else 0
            return _WaitNode(page, kind="message", message_id=message_id)
        if self.selector in ATTACH_BUTTON_SELECTORS:
            return _WaitNode(page, kind="attach")
        if self.selector in MENU_ITEM_SELECTORS:
            label = page.labels[index] if index < len(page.labels) else ""
            return _WaitNode(page, kind="menu", label=label)
        if self.selector in MEDIA_CONFIRM_SELECTORS:
            return _WaitNode(page, kind="confirm")
        if self.selector in CONFIRM_DIALOG_SELECTORS:
            return _WaitNode(page, kind="confirm", label="Delete")
        if self.selector in MEDIA_CAPTION_SELECTORS:
            return _WaitNode(page, kind="caption")
        return _WaitNode(page, kind="other")

    @property
    def first(self) -> _WaitNode:
        if "input[type=file]" in self.selector:
            return _WaitNode(self.page, kind="file")
        return self.nth(0)


class _WaitsPage:
    """DOM fake where controls appear after a bounded number of polls."""

    def __init__(
        self,
        *,
        labels: tuple[str, ...] = ("Reply",),
        menu_after: int = 0,
        right_click_raises: bool = False,
        editor_after: int = 0,
        confirm_after: int = 0,
        caption_box: bool = True,
        attach_supported: bool = False,
        messages: list[dict] | None = None,
        stale_after_delete: bool = False,
        delete_never_removes: bool = False,
    ):
        self.url = "https://web.telegram.org/a/"
        self.labels = list(labels)
        self.menu_after = menu_after
        self.right_click_raises = right_click_raises
        self.editor_after = editor_after
        self.confirm_after = confirm_after
        self.caption_box = caption_box
        self.attach_supported = attach_supported
        self.menu_open = False
        self.editor_open = False
        self.confirm_open = False
        self.menu_polls = 0
        self.editor_polls = 0
        self.confirm_polls = 0
        self.dialog_polls = 0
        self.attach_clicks = 0
        self.right_clicks = 0
        self.clicks: list[str] = []
        self.uploads: list[tuple[str, ...]] = []
        self.captions: list[str] = []
        self.confirm_clicks = 0
        self.messages = list(messages or [])
        self.stale_after_delete = stale_after_delete
        self.delete_never_removes = delete_never_removes
        self.current_delete_id = 0
        self.pending_removals: set[int] = set()
        self.reloads = 0

    def remove_message(self, message_id: int) -> None:
        self.messages = [
            item for item in self.messages if int(item["id"]) != int(message_id)
        ]

    async def evaluate(self, script: str):
        if "user_auth" in script:
            return {
                "userId": 9191771888,
                "username": "LightNight35",
                "source": "user_auth",
            }
        if "data-mid" in script:
            return [dict(item) for item in self.messages]
        return None

    async def reload(self) -> None:
        self.reloads += 1
        for message_id in sorted(self.pending_removals):
            self.remove_message(message_id)
        self.pending_removals.clear()

    def locator(self, selector: str) -> _WaitLocator:
        return _WaitLocator(self, selector)


@pytest.mark.asyncio
async def test_telegram_web_reply_waits_for_the_context_menu():
    page = _WaitsPage(labels=("Reply\nCtrl+Down", "Edit"), menu_after=2)
    adapter = TelegramWebPage(page, timeout_ms=2000)
    await adapter.start_reply(10)

    assert page.right_clicks == 1
    # The shortcut suffix must not prevent the Reply item from being matched.
    assert page.clicks == ["Reply\nCtrl+Down"]
    assert "Edit" not in page.clicks
    # The old one-shot lookup failed on the first frame; the bounded wait
    # polled the menu until Telegram Web rendered it.
    assert page.menu_polls >= 3


@pytest.mark.asyncio
async def test_telegram_web_reply_menu_timeout_is_typed_and_bounded():
    page = _WaitsPage(labels=(), menu_after=0)
    adapter = TelegramWebPage(page, timeout_ms=80)
    started = time.monotonic()
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.start_reply(10)
    elapsed = time.monotonic() - started

    message = str(excinfo.value)
    assert "context menu item not found: reply" in message
    assert "waited 80 ms" in message
    assert elapsed < 2.0


@pytest.mark.asyncio
async def test_telegram_web_blocked_right_click_is_a_ui_error_not_a_timeout():
    page = _WaitsPage(right_click_raises=True)
    adapter = TelegramWebPage(page, timeout_ms=80)
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.start_reply(10)
    assert "context menu could not be opened" in str(excinfo.value)


@pytest.mark.asyncio
async def test_telegram_web_media_waits_for_editor_caption_and_send(tmp_path):
    page = _WaitsPage(editor_after=1, confirm_after=1)
    adapter = TelegramWebPage(page, timeout_ms=3000)
    photo = tmp_path / "photo.jpg"
    await adapter.send_files([photo], caption="подпись")

    assert page.uploads == [(str(photo),)]
    assert page.captions == ["подпись"]
    assert page.confirm_clicks == 1
    assert page.editor_polls >= 2
    assert page.confirm_polls >= 2


@pytest.mark.asyncio
async def test_telegram_web_media_editor_timeout_is_typed(tmp_path):
    page = _WaitsPage(editor_after=9999)
    adapter = TelegramWebPage(page, timeout_ms=80)
    with pytest.raises(BrowserUiError) as excinfo:
        await adapter.send_files([tmp_path / "photo.jpg"], caption="x")
    message = str(excinfo.value)
    assert "media editor" in message
    assert "waited 80 ms" in message
    assert page.confirm_clicks == 0


class _Chooser:
    def __init__(self, page: "_ChooserPage"):
        self.page = page

    async def set_files(self, paths) -> None:
        self.page.uploads.append(tuple(str(path) for path in paths))
        self.page.editor_open = True


class _ChooserContext:
    def __init__(self, page: "_ChooserPage"):
        self.page = page

    async def __aenter__(self) -> "_ChooserContext":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False

    @property
    def value(self):
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        future.set_result(_Chooser(self.page))
        return future


class _ChooserPage(_WaitsPage):
    """Playwright page double with the real attach-menu -> file-chooser path."""

    def __init__(self):
        super().__init__(
            labels=("Photo or Video",),
            menu_after=0,
            editor_after=0,
            confirm_after=0,
            attach_supported=True,
        )

    def expect_file_chooser(self, timeout=None) -> _ChooserContext:
        return _ChooserContext(self)


@pytest.mark.asyncio
async def test_telegram_web_photo_uses_attach_menu_and_file_chooser(tmp_path):
    page = _ChooserPage()
    adapter = TelegramWebPage(page, timeout_ms=2000)
    photo = tmp_path / "photo.jpg"
    await adapter.send_files([photo], caption="подпись")

    assert page.attach_clicks == 1
    assert page.uploads == [(str(photo),)]
    assert page.captions == ["подпись"]
    assert page.confirm_clicks == 1


@pytest.mark.asyncio
async def test_telegram_web_delete_uses_bounded_menu_and_confirmation(monkeypatch):
    from tools.telegram_e2e import telegram_web

    monkeypatch.setattr(telegram_web, "DELETE_VERIFY_TIMEOUT_MS", 80)
    page = _WaitsPage(
        labels=("Delete",), menu_after=2, confirm_after=2,
        messages=[{"id": 10, "own": True, "text": "mine"}],
    )
    adapter = TelegramWebPage(page, timeout_ms=2000)
    outcome = await adapter.delete_messages([10])
    assert outcome.deleted == [10]
    assert outcome.remaining == []
    assert outcome.reloaded is False
    assert page.clicks == ["Delete"]
    assert page.confirm_clicks == 1


@pytest.mark.asyncio
async def test_telegram_web_delete_verifies_a_stale_bubble_after_one_reload(monkeypatch):
    from tools.telegram_e2e import telegram_web

    monkeypatch.setattr(telegram_web, "DELETE_VERIFY_TIMEOUT_MS", 80)
    page = _WaitsPage(
        labels=("Delete",),
        messages=[{"id": 10, "own": True, "text": "mine"}],
        stale_after_delete=True,
    )
    adapter = TelegramWebPage(page, timeout_ms=2000)
    outcome = await adapter.delete_messages([10])
    assert outcome.deleted == [10]
    assert outcome.remaining == []
    assert outcome.reloaded is True
    assert page.reloads == 1
    # The report only claims removal after the reload proved it.
    assert page.messages == []


@pytest.mark.asyncio
async def test_telegram_web_delete_never_claims_a_bubble_that_stays(monkeypatch):
    from tools.telegram_e2e import telegram_web

    monkeypatch.setattr(telegram_web, "DELETE_VERIFY_TIMEOUT_MS", 80)
    page = _WaitsPage(
        labels=("Delete",),
        messages=[{"id": 10, "own": True, "text": "mine"}],
        delete_never_removes=True,
    )
    adapter = TelegramWebPage(page, timeout_ms=2000)
    outcome = await adapter.delete_messages([10])
    assert outcome.deleted == []
    assert outcome.remaining == [10]
    assert page.reloads == 1


# ---------------------------------------------------------------------------
# Chat-list screen must not masquerade as an empty chat
# ---------------------------------------------------------------------------


def _chat_list_with_header() -> PageState:
    return PageState(
        url="https://web.telegram.org/k/",
        has_composer=False,
        chat_title=TEST_CHAT_TITLE,
        ui_variant="k",
        profile_persistence=PERSISTED_PROFILE,
        peer_id=None,
    )


class _RecoveringComposerAdapter(FakeAdapter):
    def __init__(self, *, recover_after: int):
        super().__init__(_chat_list_with_header(), _identity())
        self.recover_after = recover_after
        self.snapshots = 0

    async def snapshot(self) -> PageState:
        self.snapshots += 1
        if self.snapshots > self.recover_after:
            self.state = _authenticated_state()
        return await super().snapshot()


@pytest.mark.asyncio
async def test_messages_refuses_a_chat_list_with_a_stale_header(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_TIMEOUT_MS", 40)
    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_POLL_S", 0.005)
    runtime, runner, _session = _runtime(
        _workspace_profile("chat-list-header"),
        tmp_path,
        FakeAdapter(_chat_list_with_header(), _identity()),
    )
    try:
        await runtime.start()
        with pytest.raises(BrowserUiError) as excinfo:
            await runtime.execute("messages", {"limit": 5})
    finally:
        await runtime.close()

    assert "chat list" in str(excinfo.value)
    assert not [call for call in runner.calls if call[0] == "get_messages"]


@pytest.mark.asyncio
async def test_messages_recovers_when_the_composer_appears(tmp_path, monkeypatch):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_TIMEOUT_MS", 500)
    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_POLL_S", 0.005)
    runtime, runner, _session = _runtime(
        _workspace_profile("chat-list-recover"),
        tmp_path,
        _RecoveringComposerAdapter(recover_after=4),
    )
    try:
        await runtime.start()
        messages = await runtime.execute("messages", {"limit": 5})
    finally:
        await runtime.close()

    assert messages[0]["message_id"] == 10
    assert ("open",) in runner.calls
    assert [call for call in runner.calls if call[0] == "get_messages"]


class _ReloadRecoveringAdapter(FakeAdapter):
    def __init__(self):
        super().__init__(_chat_list_with_header(), _identity())
        self.reloaded = False

    async def reload(self) -> None:
        self.reloaded = True
        self.state = _authenticated_state()


@pytest.mark.asyncio
async def test_messages_reloads_a_stuck_hash_only_chat(tmp_path, monkeypatch):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_TIMEOUT_MS", 40)
    monkeypatch.setattr(browser_gateway, "CHAT_SURFACE_POLL_S", 0.005)
    adapter = _ReloadRecoveringAdapter()
    runtime, runner, _session = _runtime(
        _workspace_profile("chat-list-reload"), tmp_path, adapter
    )
    try:
        await runtime.start()
        messages = await runtime.execute("messages", {"limit": 5})
    finally:
        await runtime.close()

    assert adapter.reloaded is True
    assert messages[0]["message_id"] == 10
    assert [call for call in runner.calls if call[0] == "get_messages"]


# ---------------------------------------------------------------------------
# Live smoke (owner's signed-in profile; no send)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.getenv("TELEGRAM_E2E_BROWSER_SMOKE") != "1",
    reason="live browser smoke is opt-in via TELEGRAM_E2E_BROWSER_SMOKE=1",
)
def test_live_browser_smoke_reports_auth_and_identity(tmp_path):
    from tools.telegram_e2e.browser_gateway import _run_check

    profile = Path(
        os.getenv("TELEGRAM_E2E_BROWSER_PROFILE", "")
        or DEFAULT_BROWSER_PROFILE_DIR
    )
    config = BrowserGatewayConfig(
        profile_dir=profile,
        uploads_dir=tmp_path / "uploads",
        screenshots_dir=tmp_path / "screenshots",
        lock_path=tmp_path / "lock",
        tcp_host="127.0.0.1",
        tcp_port=0,
    )
    assert _run_check(config) in {0, 2, 3, 4, 5}


# ---------------------------------------------------------------------------
# CLI config: loopback-only and durable profile
# ---------------------------------------------------------------------------


def test_check_queries_running_runner_instead_of_second_browser(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    config = _config(_workspace_profile("check-busy"), tmp_path)
    lock = browser_gateway.ProcessLock(config.lock_path)
    assert lock.acquire() is True

    class FakeClient:
        def request(self, op, args):
            return Response(
                ok=True,
                op=op,
                request_id="r",
                result={
                    "authorized": True,
                    "state": "authenticated",
                    "identity": {"verified": True},
                },
            )

        def close(self):
            return None

    def boom(*args, **kwargs):
        raise AssertionError("check must not launch a second Chromium")

    monkeypatch.setattr(browser_gateway, "_runner_client", lambda c: FakeClient())
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", boom)
    try:
        assert browser_gateway._run_check(config) == 0
    finally:
        lock.release()


def test_check_returns_runner_active_when_ipc_does_not_answer(
    tmp_path, monkeypatch, capsys
):
    from tools.telegram_e2e import browser_gateway

    config = _config(_workspace_profile("check-busy-dead"), tmp_path)
    lock = browser_gateway.ProcessLock(config.lock_path)
    assert lock.acquire() is True

    class DeadClient:
        def request(self, op, args):
            raise OSError("no listener")

        def close(self):
            return None

    monkeypatch.setattr(
        browser_gateway, "_runner_client", lambda c: DeadClient()
    )
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", lambda *a: None)
    try:
        rc = browser_gateway._run_check(config)
    finally:
        lock.release()
    assert rc == 6
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "busy"
    assert payload["error"]["details"]["reason"] == "runner_active"


def test_resolve_config_defaults_to_loopback_and_durable_profile(monkeypatch):
    from tools.telegram_e2e import browser_gateway
    from tools.telegram_e2e.endpoint import DEFAULT_ENDPOINT_FILE

    monkeypatch.delenv("ADMINBOT_E2E_TCP", raising=False)
    monkeypatch.delenv("TELEGRAM_E2E_BROWSER_PROFILE", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_ENDPOINT_FILE", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_BROWSER_CHANNEL", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_BROWSER_EXECUTABLE", raising=False)
    parser = browser_gateway._build_parser()
    args = parser.parse_args(["serve"])
    config = resolve_config(args)
    assert config.tcp_host == "127.0.0.1"
    assert config.tcp_port == 8799
    assert config.endpoint_file == DEFAULT_ENDPOINT_FILE
    assert config.profile_dir == DEFAULT_BROWSER_PROFILE_DIR.resolve()
    assert config.launch.as_dict() == {"channel": "none", "executable": None}


def test_resolve_config_forwards_channel_and_executable(tmp_path, monkeypatch):
    from tools.telegram_e2e import browser_gateway

    binary = tmp_path / "msedge.exe"
    binary.write_bytes(b"")
    monkeypatch.setenv(
        "TELEGRAM_E2E_BROWSER_PROFILE",
        str(_workspace_profile("resolve-launch")),
    )
    monkeypatch.setenv("ADMINBOT_E2E_BROWSER_CHANNEL", "chrome")
    monkeypatch.setenv("ADMINBOT_E2E_BROWSER_EXECUTABLE", str(binary))
    args = browser_gateway._build_parser().parse_args(["serve"])
    config = resolve_config(args)
    assert config.launch.channel == "chrome"
    assert config.launch.executable == binary.resolve()
    assert config.launch.launch_kwargs() == {
        "channel": "chrome",
        "executable_path": str(binary.resolve()),
    }


def test_unknown_channel_fails_fast_before_any_launch(
    tmp_path, monkeypatch, capsys
):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setenv(
        "TELEGRAM_E2E_BROWSER_PROFILE",
        str(_workspace_profile("bad-channel")),
    )
    monkeypatch.setenv("ADMINBOT_E2E_BROWSER_CHANNEL", "firefox")
    monkeypatch.setenv(
        "ADMINBOT_E2E_ENDPOINT_FILE", str(tmp_path / "endpoint.json")
    )
    monkeypatch.delenv("ADMINBOT_E2E_TCP", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_SOCKET", raising=False)

    def boom(*args, **kwargs):
        raise AssertionError("an invalid channel must not launch a browser")

    monkeypatch.setattr(browser_gateway, "BrowserRuntime", boom)
    rc = browser_gateway.main(["check"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "BrowserLaunchConfigError" in captured.err
    assert "unknown_channel" not in captured.err  # reason is typed, not printed
    assert "chrome" in captured.err
    assert not (tmp_path / "endpoint.json").exists()


def test_startup_payload_reports_effective_launch(tmp_path):
    from tools.telegram_e2e import browser_gateway

    config = replace(
        _config(_workspace_profile("startup-launch"), tmp_path),
        launch=BrowserLaunch(channel="chrome"),
    )
    runtime = _ServeRuntime(config)
    payload = browser_gateway._startup_payload(
        config,
        runtime,
        endpoint="tcp:127.0.0.1:8799",
        port_fallback=False,
        endpoint_published=True,
        identity_payload=None,
    )
    assert payload["ok"] is True
    assert payload["launch"] == {"channel": "chrome", "executable": None}
    assert str(config.profile_dir) not in json.dumps(payload)


@pytest.mark.asyncio
async def test_status_and_diagnose_report_launch_without_profile_paths(
    tmp_path,
):
    profile = _workspace_profile("launch-status")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    adapter = FakeAdapter(_authenticated_state(), _identity())
    runner = FakeRunner(adapter)
    session = FakeSession()

    async def factory():
        return runner, session

    config = replace(
        _config(profile, tmp_path), launch=BrowserLaunch(channel="msedge")
    )
    runtime = BrowserRuntime(config, runner_factory=factory)
    try:
        await runtime.start()
        status = await runtime.status()
        auth = await runtime.auth_status()
        diagnose = await runtime._diagnose()
    finally:
        await runtime.close()
        shutil.rmtree(profile, ignore_errors=True)
    expected = {"channel": "msedge", "executable": None}
    assert status["browser"]["launch"] == expected
    assert auth["launch"] == expected
    assert diagnose["launch"] == expected
    assert str(profile) not in json.dumps(status)
    assert str(profile) not in json.dumps(auth)


# ---------------------------------------------------------------------------
# Busy-port fallback and published-endpoint discovery
# ---------------------------------------------------------------------------


class _ServeRuntime:
    """Minimal runtime stub: serve() must never launch a real Chromium here."""

    _runner = None
    _profile_was_persisted = False

    def __init__(self, config):
        self.config = config
        self.closed = False

    async def start(self) -> None:
        return None

    async def probe(self):
        raise AssertionError("probe must not run without a real browser")

    async def close(self) -> None:
        self.closed = True

    def _cached_state(self):
        return "not_checked", "", "unknown"

    def prune_artifacts(self, hours):
        return {"removed_files": 0, "older_than_hours": hours}

    async def execute(self, op, args):
        if op == "ping":
            return {"pong": True}
        if op == "auth_status":
            return {
                "authorized": False,
                "page_authenticated": False,
                "state": "transport_unavailable",
                "reason": "transient_network",
                "identity": {"verified": False},
            }
        return {"ok": True}


def _free_loopback_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


async def _wait_for_published_endpoint(path: Path, timeout: float = 10.0):
    from tools.telegram_e2e.endpoint import read_endpoint

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        published = read_endpoint(path)
        if published is not None:
            return published
        await asyncio.sleep(0.02)
    raise AssertionError("the runner did not publish its endpoint")


async def _stop_serve_task(task: asyncio.Task) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_serve_binds_free_port_when_requested_port_is_busy(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway
    from tools.telegram_e2e.protocol import decode_response, encode_request

    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    busy_port = int(blocker.getsockname()[1])
    endpoint_file = tmp_path / "state" / "endpoint.json"
    config = replace(
        _config(_workspace_profile("serve-busy"), tmp_path),
        tcp_port=busy_port,
        endpoint_file=endpoint_file,
    )
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", _ServeRuntime)
    task = asyncio.create_task(browser_gateway.serve(config))
    try:
        published = await _wait_for_published_endpoint(endpoint_file)
        assert published.port != busy_port
        assert 0 < published.port <= 65535
        assert published.host == "127.0.0.1"
        assert published.pid == os.getpid()
        if os.name == "posix":
            assert endpoint_file.stat().st_mode & 0o077 == 0

        reader, writer = await asyncio.open_connection(
            published.host, published.port
        )
        try:
            writer.write(
                encode_request(
                    parse_request({"op": "ping", "args": {}})
                )
            )
            await writer.drain()
            response = decode_response(
                await asyncio.wait_for(reader.readline(), 5)
            )
        finally:
            writer.close()
            await writer.wait_closed()
        assert response.ok is True
        assert response.result == {"pong": True}
    finally:
        await _stop_serve_task(task)
        blocker.close()
    assert not endpoint_file.exists()


@pytest.mark.asyncio
async def test_cli_discovers_published_endpoint_without_tcp(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway, gateway_cli

    endpoint_file = tmp_path / "state" / "endpoint.json"
    config = replace(
        _config(_workspace_profile("serve-discover"), tmp_path),
        tcp_port=0,
        endpoint_file=endpoint_file,
    )
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", _ServeRuntime)
    for name in ("ADMINBOT_E2E_TCP", "ADMINBOT_E2E_SOCKET", "ADMINBOT_E2E_MODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMINBOT_E2E_ENDPOINT_FILE", str(endpoint_file))
    task = asyncio.create_task(browser_gateway.serve(config))
    try:
        published = await _wait_for_published_endpoint(endpoint_file)
        assert published.port > 0
        rc = await asyncio.to_thread(
            gateway_cli.main, ["--mode", "local", "status"]
        )
        assert rc == 0
    finally:
        await _stop_serve_task(task)


@pytest.mark.asyncio
async def test_explicit_tcp_overrides_published_endpoint(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway, gateway_cli
    from tools.telegram_e2e.endpoint import RunnerEndpoint, write_endpoint

    runtime = _ServeRuntime(None)
    config = _config(_workspace_profile("explicit-tcp"), tmp_path)
    service = BrowserGatewayService(config, runtime)

    async def handler(reader, writer):
        await _handle_client(service, config, reader, writer)

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    live_port = int(server.sockets[0].getsockname()[1])
    endpoint_file = tmp_path / "state" / "endpoint.json"
    write_endpoint(
        RunnerEndpoint("127.0.0.1", _free_loopback_port()), endpoint_file
    )
    monkeypatch.setenv("ADMINBOT_E2E_ENDPOINT_FILE", str(endpoint_file))
    monkeypatch.delenv("ADMINBOT_E2E_TCP", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_SOCKET", raising=False)
    try:
        rc = await asyncio.to_thread(
            gateway_cli.main,
            ["--mode", "local", "--tcp", f"127.0.0.1:{live_port}", "status"],
        )
    finally:
        server.close()
        await server.wait_closed()
    assert rc == 0


@pytest.mark.asyncio
async def test_stale_published_endpoint_is_a_typed_error_not_a_hang(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import gateway_cli
    from tools.telegram_e2e.endpoint import RunnerEndpoint, write_endpoint
    from tools.telegram_e2e.errors import GatewayUnavailable
    from tools.telegram_e2e.gateway_client import GatewayClient
    from tools.telegram_e2e.protocol import PING

    endpoint_file = tmp_path / "state" / "endpoint.json"
    write_endpoint(
        RunnerEndpoint("127.0.0.1", _free_loopback_port()), endpoint_file
    )
    monkeypatch.setenv("ADMINBOT_E2E_ENDPOINT_FILE", str(endpoint_file))
    for name in ("ADMINBOT_E2E_TCP", "ADMINBOT_E2E_SOCKET", "ADMINBOT_E2E_MODE"):
        monkeypatch.delenv(name, raising=False)

    client = GatewayClient(mode="local", timeout=5.0)
    with pytest.raises(GatewayUnavailable) as excinfo:
        await asyncio.wait_for(
            asyncio.to_thread(client.request, PING, {}), timeout=10
        )
    assert getattr(excinfo.value, "reason", None) == "endpoint_stale"

    rc = await asyncio.to_thread(gateway_cli.main, ["--mode", "local", "status"])
    assert rc == 5


@pytest.mark.asyncio
async def test_serve_clears_a_stale_endpoint_left_by_a_killed_runner(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway
    from tools.telegram_e2e.endpoint import RunnerEndpoint, write_endpoint

    endpoint_file = tmp_path / "state" / "endpoint.json"
    write_endpoint(
        RunnerEndpoint("127.0.0.1", _free_loopback_port(), 999999), endpoint_file
    )
    assert endpoint_file.exists()

    def fail_publish(*args, **kwargs):
        raise OSError("simulated full disk")

    # Keep the stale file from being overwritten, so only the startup cleanup
    # can remove it.  A fresh start must not leave a dead pid published.
    monkeypatch.setattr(browser_gateway, "write_endpoint", fail_publish)
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", _ServeRuntime)
    config = replace(
        _config(_workspace_profile("serve-stale"), tmp_path),
        tcp_port=0,
        endpoint_file=endpoint_file,
    )
    task = asyncio.create_task(browser_gateway.serve(config))
    try:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and endpoint_file.exists():
            await asyncio.sleep(0.01)
        assert not endpoint_file.exists()
        assert not task.done()
    finally:
        await _stop_serve_task(task)
    assert not endpoint_file.exists()


def test_endpoint_state_file_roundtrip_and_guards(tmp_path, monkeypatch):
    from tools.telegram_e2e.endpoint import (
        RunnerEndpoint,
        clear_endpoint,
        endpoint_file_path,
        read_endpoint,
        write_endpoint,
    )

    monkeypatch.setenv("ADMINBOT_E2E_ENDPOINT_FILE", str(tmp_path / "e.json"))
    assert endpoint_file_path() == tmp_path / "e.json"

    path = tmp_path / "endpoint.json"
    assert read_endpoint(path) is None
    assert write_endpoint(RunnerEndpoint("127.0.0.1", 4711, 99), path) == path
    assert read_endpoint(path) == RunnerEndpoint("127.0.0.1", 4711, 99)

    path.write_text("{not json", encoding="utf-8")
    assert read_endpoint(path) is None
    path.write_text(
        json.dumps({"host": "10.0.0.5", "port": 1234}), encoding="utf-8"
    )
    assert read_endpoint(path) is None
    path.write_text(
        json.dumps({"host": "127.0.0.1", "port": 0}), encoding="utf-8"
    )
    assert read_endpoint(path) is None

    write_endpoint(RunnerEndpoint("127.0.0.1", 4711), path)
    assert (
        clear_endpoint(path, endpoint=RunnerEndpoint("127.0.0.1", 4712))
        is False
    )
    assert read_endpoint(path) is not None
    assert (
        clear_endpoint(path, endpoint=RunnerEndpoint("127.0.0.1", 4711))
        is True
    )
    assert read_endpoint(path) is None


# ---------------------------------------------------------------------------
# Media staging without env and check-with-fallback
# ---------------------------------------------------------------------------


def test_stage_upload_defaults_to_canonical_uploads_dir(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e.browser import DEFAULT_UPLOADS_DIR
    from tools.telegram_e2e.gateway_client import GatewayClient

    monkeypatch.delenv("ADMINBOT_E2E_UPLOADS", raising=False)
    client = GatewayClient(mode="local", timeout=5.0)
    assert client._local_uploads == DEFAULT_UPLOADS_DIR

    source = tmp_path / "shot.png"
    source.write_bytes(b"\x89PNG-fake")
    staged = client.stage_upload(source)
    try:
        target = Path(staged)
        assert target.parent == DEFAULT_UPLOADS_DIR
        assert target.read_bytes() == b"\x89PNG-fake"
    finally:
        Path(staged).unlink(missing_ok=True)


def test_stage_upload_env_override_wins(tmp_path, monkeypatch):
    from tools.telegram_e2e.gateway_client import GatewayClient

    override = tmp_path / "custom-uploads"
    monkeypatch.setenv("ADMINBOT_E2E_UPLOADS", str(override))
    source = tmp_path / "shot.png"
    source.write_bytes(b"\x89PNG-fake")

    client = GatewayClient(mode="local", timeout=5.0)
    assert client._local_uploads == override
    staged = client.stage_upload(source)
    assert Path(staged).parent == override.resolve()
    assert Path(staged).read_bytes() == b"\x89PNG-fake"


def test_stage_upload_invalid_uploads_path_is_typed(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e.gateway_client import GatewayClient

    bad = tmp_path / "uploads-file"
    bad.write_bytes(b"not a directory")
    monkeypatch.setenv("ADMINBOT_E2E_UPLOADS", str(bad))
    source = tmp_path / "shot.png"
    source.write_bytes(b"\x89PNG-fake")

    client = GatewayClient(mode="local", timeout=5.0)
    with pytest.raises(GatewayUnavailable) as excinfo:
        client.stage_upload(source)
    assert "uploads" in str(excinfo.value)


def test_non_loopback_endpoint_env_is_a_typed_error(monkeypatch):
    from tools.telegram_e2e.gateway_client import GatewayClient

    monkeypatch.setenv("ADMINBOT_E2E_TCP", "10.0.0.5:8799")
    with pytest.raises(GatewayUnavailable):
        GatewayClient(mode="local")


@pytest.mark.asyncio
async def test_check_busy_branch_uses_published_endpoint_on_fallback(
    tmp_path, monkeypatch, capsys
):
    from tools.telegram_e2e import browser_gateway

    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    busy_port = int(blocker.getsockname()[1])
    endpoint_file = tmp_path / "state" / "endpoint.json"
    config = replace(
        _config(_workspace_profile("check-fallback"), tmp_path),
        tcp_port=busy_port,
        endpoint_file=endpoint_file,
    )
    monkeypatch.setattr(browser_gateway, "BrowserRuntime", _ServeRuntime)
    task = asyncio.create_task(browser_gateway.serve(config))
    try:
        published = await _wait_for_published_endpoint(endpoint_file)
        assert published.port != busy_port
        capsys.readouterr()  # drop the startup JSON
        rc = await asyncio.to_thread(browser_gateway._run_check, config)
        payload = json.loads(capsys.readouterr().out)
    finally:
        await _stop_serve_task(task)
        blocker.close()
    # 5 = a real auth_status response (transport_unavailable); 6 would be the
    # old "runner_active" path that dialled the busy configured port.
    assert rc == 5
    assert payload.get("ok") is True
    assert payload.get("result", {}).get("state") == "transport_unavailable"
# ---------------------------------------------------------------------------
# Attach mode: the browser lifecycle is separate from the gateway
# ---------------------------------------------------------------------------


def _attach_config(profile: Path, tmp_path: Path, cdp: str = "http://127.0.0.1:9222") -> BrowserGatewayConfig:
    return replace(
        _config(profile, tmp_path),
        mode=MODE_ATTACH,
        cdp_url=cdp,
    )


def _attach_session_stub(adapter: FakeAdapter, *, failure: BaseException | None = None):
    created: dict[str, object] = {}

    class StubSession:
        def __init__(self, target, **kwargs):
            created["target"] = target
            self.target = target
            self.closed = False

        async def open(self):
            if failure is not None:
                raise failure
            return adapter

        def is_alive(self) -> bool:
            return not self.closed

        async def close(self) -> None:
            self.closed = True

    return StubSession, created


@pytest.mark.asyncio
async def test_attach_runtime_never_launches_and_reports_mode_cdp_page(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    adapter = FakeAdapter(_authenticated_state(), _identity())
    stub, created = _attach_session_stub(adapter)
    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    config = _attach_config(_workspace_profile("attach-status"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
        status = await runtime.status()
        auth = await runtime.auth_status()
        diagnose = await runtime._diagnose()
        report = await runtime.probe_report()
    finally:
        await runtime.close()

    target = created["target"]
    assert target.mode == MODE_ATTACH
    assert target.cdp_url == "http://127.0.0.1:9222"
    assert status["browser"]["mode"] == MODE_ATTACH
    assert status["browser"]["cdp"] == "http://127.0.0.1:9222"
    assert status["browser"]["page_url"] == "https://web.telegram.org/a/"
    assert status["browser"]["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    assert status["browser"]["launch"] is None
    assert auth["mode"] == MODE_ATTACH
    assert auth["page_url"] == "https://web.telegram.org/a/"
    assert auth["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    assert auth["launch"] is None
    assert diagnose["mode"] == MODE_ATTACH
    assert diagnose["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    assert report["mode"] == MODE_ATTACH
    assert report["page_url"] == "https://web.telegram.org/a/"
    assert report["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    # The attached page is the owner's: close disconnects, never closes it.
    assert adapter.raise_on_snapshot is None


@pytest.mark.asyncio
async def test_attach_operations_keep_identity_and_chat_guards(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    adapter = FakeAdapter(_authenticated_state(), _identity())
    stub, _created = _attach_session_stub(adapter)
    created_runners: list = []

    def runner_factory(adapter, chat_id, **kwargs):
        runner = FakeRunner(adapter)
        runner.kwargs = kwargs
        created_runners.append(runner)
        return runner

    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    monkeypatch.setattr(browser_gateway, "BrowserRunner", runner_factory)
    config = _attach_config(_workspace_profile("attach-ops"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
        messages = await runtime.execute("messages", {"limit": 5})
        sent = await runtime.execute(
            "send", {"kind": "text", "text": "hello"}
        )
    finally:
        await runtime.close()

    assert messages[0]["message_id"] == 10
    assert sent["message_id"] == 101
    assert created_runners[0].kwargs["recheck_chat"] is True
    # Same canonical chat and mutating-action recheck as launch mode.
    assert created_runners[0].calls[0] == ("get_messages", 5, None, None)


@pytest.mark.asyncio
async def test_attach_opens_mapped_chat_and_recovers_from_chat_list(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    adapter = RecoveringAdapter(
        recovered_state=_authenticated_state(),
        identity=_identity(),
        recover_on=2,
    )
    stub, _created = _attach_session_stub(adapter)
    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    config = _attach_config(_workspace_profile("attach-chat-list"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
        # Attach opened the canonical chat but the fake page was still on the
        # chat list; probe must try the mapped deep link again before giving up.
        probe = await runtime.probe()
        auth = await runtime.auth_status()
    finally:
        await runtime.close()

    assert probe.state == AUTHENTICATED
    assert probe.failure is None
    assert probe.page_peer_id == TEST_CHAT_WEB_PEER_ID
    assert auth["authorized"] is True
    assert auth["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    assert adapter.open_calls == [TEST_CHAT_ID, TEST_CHAT_ID]
    assert adapter.wait_calls == [
        browser_gateway.ATTACH_CHAT_TIMEOUT_MS,
        browser_gateway.ATTACH_CHAT_TIMEOUT_MS,
    ]


@pytest.mark.asyncio
async def test_attach_chat_list_timeout_is_typed_dom_changed(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    adapter = RecoveringAdapter(
        recovered_state=_authenticated_state(),
        identity=_identity(),
        recover_on=99,
    )
    stub, _created = _attach_session_stub(adapter)
    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    config = _attach_config(_workspace_profile("attach-chat-timeout"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
        probe = await runtime.probe()
    finally:
        await runtime.close()

    assert probe.state == browser_auth.UNKNOWN
    assert probe.failure is not None
    assert probe.failure.reason == "dom_changed"
    assert probe.failure.next_action == browser_auth.NEXT_INSPECT
    # Two bounded attempts (attach + probe), not an endless retry.
    assert len(adapter.open_calls) == 2
    assert len(adapter.wait_calls) == 2


@pytest.mark.parametrize(
    "reason",
    [BROWSER_NOT_RUNNING, FOREIGN_ORIGIN],
)
@pytest.mark.asyncio
async def test_attach_failure_stays_up_with_typed_reason(
    tmp_path, monkeypatch, reason
):
    from tools.telegram_e2e import browser_gateway

    adapter = FakeAdapter(_authenticated_state(), _identity())
    failure = BrowserAttachError(
        "attach unavailable",
        reason=reason,
        next_action=NEXT_START_SHORTCUT,
    )
    stub, _ = _attach_session_stub(adapter, failure=failure)
    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    config = _attach_config(_workspace_profile(f"attach-{reason}"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        # Startup must not crash or fall back to launching a browser.
        await runtime.start()
        probe = await runtime.probe()
        status = await runtime.status()
        auth = await runtime.auth_status()
        diagnose = await runtime._diagnose()
        startup = browser_gateway._startup_payload(
            config,
            runtime,
            endpoint="tcp:127.0.0.1:8799",
            port_fallback=False,
            endpoint_published=True,
            identity_payload=None,
        )
        with pytest.raises(BrowserAttachError) as info:
            await runtime.execute("messages", {})
    finally:
        await runtime.close()

    assert probe.state == TRANSPORT_UNAVAILABLE
    assert probe.failure is not None
    assert probe.failure.reason == reason
    assert probe.failure.next_action == NEXT_START_SHORTCUT
    assert status["browser"]["state"] == TRANSPORT_UNAVAILABLE
    assert status["browser"]["last_failure"]["reason"] == reason
    assert auth["authorized"] is False
    assert auth["next_action"] == NEXT_START_SHORTCUT
    assert diagnose["failure"]["next_action"] == NEXT_START_SHORTCUT
    assert startup["state"] == TRANSPORT_UNAVAILABLE
    assert startup["last_failure"]["reason"] == reason
    assert info.value.reason == reason
    code, _message, retryable, details = map_error(info.value, "messages")
    assert code == NETWORK_UNAVAILABLE
    assert retryable is True
    assert details == {"reason": reason, "next_action": NEXT_START_SHORTCUT}


def test_startup_payload_attach_reports_mode_cdp_and_page(tmp_path):
    from tools.telegram_e2e import browser_gateway

    config = _attach_config(
        _workspace_profile("attach-startup"), tmp_path, "http://127.0.0.1:9333"
    )
    runtime = _ServeRuntime(config)
    payload = browser_gateway._startup_payload(
        config,
        runtime,
        endpoint="tcp:127.0.0.1:8799",
        port_fallback=False,
        endpoint_published=True,
        identity_payload=None,
        page_url="https://web.telegram.org/k/",
        page_peer_id=TEST_CHAT_WEB_PEER_ID,
    )
    assert payload["mode"] == MODE_ATTACH
    assert payload["cdp"] == "http://127.0.0.1:9333"
    assert payload["page_url"] == "https://web.telegram.org/k/"
    assert payload["page_peer_id"] == TEST_CHAT_WEB_PEER_ID
    assert payload["launch"] is None


def test_resolve_config_attach_mode_uses_loopback_cdp(monkeypatch):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setenv(
        "TELEGRAM_E2E_BROWSER_PROFILE",
        str(_workspace_profile("resolve-attach")),
    )
    monkeypatch.setenv("ADMINBOT_E2E_BROWSER_MODE", "attach")
    monkeypatch.setenv("ADMINBOT_E2E_CDP", "http://127.0.0.1:9333")
    monkeypatch.delenv("ADMINBOT_E2E_TCP", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_SOCKET", raising=False)
    args = browser_gateway._build_parser().parse_args(["serve"])
    config = resolve_config(args)
    assert config.mode == MODE_ATTACH
    assert config.cdp_url == "http://127.0.0.1:9333"
    # A launch binary is irrelevant in attach mode.
    assert config.launch.channel is None
    assert config.launch.executable is None


@pytest.mark.parametrize(
    "env,value,reason",
    [
        ("ADMINBOT_E2E_BROWSER_MODE", "sideways", "invalid_browser_mode"),
        ("ADMINBOT_E2E_CDP", "http://10.0.0.5:9222", "non_loopback_cdp"),
        ("ADMINBOT_E2E_CDP", "http://192.168.0.3:9222", "non_loopback_cdp"),
        ("ADMINBOT_E2E_CDP", "http://127.0.0.1:notaport", "invalid_cdp_endpoint"),
    ],
)
def test_attach_config_is_typed_and_fails_before_connect(
    tmp_path, monkeypatch, capsys, env, value, reason
):
    from tools.telegram_e2e import browser_gateway

    monkeypatch.setenv(
        "TELEGRAM_E2E_BROWSER_PROFILE",
        str(_workspace_profile(f"bad-attach-{reason}")),
    )
    monkeypatch.setenv("ADMINBOT_E2E_BROWSER_MODE", "attach")
    monkeypatch.setenv("ADMINBOT_E2E_CDP", "http://127.0.0.1:9222")
    monkeypatch.setenv(env, value)
    monkeypatch.setenv(
        "ADMINBOT_E2E_ENDPOINT_FILE", str(tmp_path / "endpoint.json")
    )
    monkeypatch.delenv("ADMINBOT_E2E_TCP", raising=False)
    monkeypatch.delenv("ADMINBOT_E2E_SOCKET", raising=False)

    def boom(*args, **kwargs):
        raise AssertionError("invalid attach config must not connect or launch")

    monkeypatch.setattr(browser_gateway, "BrowserRuntime", boom)
    rc = browser_gateway.main(["check"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "BrowserAttachConfigError" in captured.err
    # The raw endpoint is never echoed in the error text.
    assert value not in captured.err
    assert not (tmp_path / "endpoint.json").exists()


def test_attach_check_uses_attach_runtime_without_launch(tmp_path, monkeypatch):
    from tools.telegram_e2e import browser_gateway

    adapter = FakeAdapter(_login_state(persisted=True))
    stub, created = _attach_session_stub(adapter)
    monkeypatch.setattr(browser_gateway, "BrowserSession", stub)
    config = _attach_config(_workspace_profile("attach-check"), tmp_path)
    rc = browser_gateway._run_check(config)
    assert rc == 3  # login_required: the profile is not signed in
    assert created["target"].mode == MODE_ATTACH
    assert created["target"].cdp_url == "http://127.0.0.1:9222"


@pytest.mark.asyncio
async def test_attach_page_closed_recovers_after_new_telegram_tab(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e import browser_gateway

    sessions: list = []

    class StubSession:
        def __init__(self, target, **kwargs):
            assert target.mode == MODE_ATTACH
            self.target = target
            self.closed = False
            self.alive = True
            sessions.append(self)

        async def open(self):
            # The second attach sees the reopened Telegram Web tab; the first
            # one had already closed its page.
            self.adapter = FakeAdapter(
                _authenticated_state() if len(sessions) > 1 else _login_state(
                    persisted=True
                ),
                _identity(),
            )
            return self.adapter

        def is_alive(self) -> bool:
            return self.alive and not self.closed

        async def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(browser_gateway, "BrowserSession", StubSession)
    config = _attach_config(_workspace_profile("attach-recover"), tmp_path)
    runtime = BrowserRuntime(config)
    try:
        await runtime.start()
        assert len(sessions) == 1
        # The owner's tab closed.  ensure_session must re-attach (re-list CDP
        # targets) instead of crashing or launching a browser.
        sessions[0].alive = False
        probe = await runtime.probe()
        status = await runtime.status()
        recovered_closed = sessions[1].closed
    finally:
        await runtime.close()

    assert len(sessions) == 2
    assert recovered_closed is False
    assert probe.state == AUTHENTICATED
    assert status["browser"]["page_url"] == "https://web.telegram.org/a/"
