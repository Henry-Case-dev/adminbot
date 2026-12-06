"""Contract tests for the browser transport and transport selection.

No browser, no Playwright, no network: the transport decision, profile rules,
auth classification, redaction and runner orchestration are exercised through
fakes.  Live Telegram Web behaviour is never faked as a result.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

import pytest
from tools.telegram_e2e import browser as browser_mod
from tools.telegram_e2e.browser import (
    DEFAULT_BROWSER_PROFILE_DIR,
    BrowserLaunch,
    BrowserRunner,
    BrowserSession,
    BrowserTarget,
    check_browser_auth,
    profile_persistence,
    require_authenticated,
    resolve_browser_profile_dir,
    resolve_browser_target,
    resolve_launch_options,
    validate_launch,
)
from tools.telegram_e2e.browser_auth import (
    AUTHENTICATED,
    FRESH_CONTEXT,
    LOGIN_REQUIRED,
    PERSISTED_PROFILE,
    SECURITY_NOTICE,
    SERVER_REVOKED,
    UNKNOWN,
    PageState,
    classify_auth,
)
from tools.telegram_e2e.diagnostics import (
    BROWSER_UNAVAILABLE,
    DISMISS_SECURITY_NOTICE,
    EMBEDDED_TAB_TOP_LEVEL_ONLY,
    REAUTHORIZE_ACCOUNT,
    TELE_CREDENTIALS_MISSING,
    TELE_NOT_AUTHORIZED,
    TELE_RETIRED,
    TELE_REVOKED,
    TELE_SESSION_MISSING,
    USE_BROWSER,
    plan_diagnosis,
)
from tools.telegram_e2e.client import DEFAULT_SESSION_DIR, repo_root
from tools.telegram_e2e.errors import (
    BrowserAttachConfigError,
    BrowserAttachError,
    BrowserChatMismatch,
    BrowserLaunchConfigError,
    BrowserLoginRequired,
    BrowserSessionRevoked,
    BrowserUiError,
    BrowserUnavailable,
    CleanupRefused,
    CredentialsMissing,
    SafetyError,
    ScenarioError,
    TransportUnavailable,
    WaitTimeout,
)
from tools.telegram_e2e.attach import (
    BROWSER_NOT_RUNNING,
    FOREIGN_ORIGIN,
    INVALID_CDP_ENDPOINT,
    MODE_ATTACH,
    is_telegram_web_surface,
    validate_attach_cdp,
)
from tools.telegram_e2e.runner import MessageRecord
from config.test_environment import (
    TEST_CHAT_RAW_PEER_ID,
    TEST_CHAT_WEB_PEER_ID,
)
from tools.telegram_e2e.safety import (
    TEST_CHAT_ID,
    TEST_CHAT_TITLE,
    assert_test_chat,
)
from tools.telegram_e2e.telegram_web import (
    MESSAGE_ID_OFFSET,
    DeleteOutcome,
    PollVoteOutcome,
    TelegramWebPage,
    chat_url,
    normalize_message_mid,
    parse_dom_messages,
    safe_page_url,
    variant_from_url,
    web_peer_id_from_url,
)
from tools.telegram_e2e.transport import normalize_transport, open_transport


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeWebPage:
    """Adapter-level fake: no DOM, just the browser transport contract."""

    def __init__(
        self,
        *,
        title: str | None = TEST_CHAT_TITLE,
        authenticated: bool = True,
        messages: list[dict] | None = None,
        fail_send: bool = False,
        state: PageState | None = None,
    ):
        self.title = title
        self.authenticated = authenticated
        self.messages = list(messages or [])
        self.fail_send = fail_send
        self.state = state
        self.calls: list[tuple] = []
        self.screenshots: list[str] = []
        self._next_id = 500

    async def open_chat(self, chat_id: int) -> None:
        self.calls.append(("open_chat", chat_id))

    async def snapshot(self) -> PageState:
        if self.state is not None:
            return self.state
        if not self.authenticated:
            return PageState(
                url="https://web.telegram.org/a/",
                has_qr=True,
                ui_variant="a",
                storage_present=False,
                profile_persistence=FRESH_CONTEXT,
            )
        return PageState(
            url="https://web.telegram.org/a/",
            has_composer=True,
            chat_title=self.title,
            ui_variant="a",
            storage_present=True,
            profile_persistence=PERSISTED_PROFILE,
        )

    async def get_dom_messages(self, limit: int = 50) -> list[dict]:
        self.calls.append(("get_messages", limit))
        if limit and limit > 0:
            return list(self.messages[-limit:])
        return list(self.messages)

    async def send_text(self, text: str) -> None:
        self.calls.append(("send_text", text))
        if self.fail_send:
            raise BrowserUiError("fake composer failure")
        self._append(text=text, own=True)

    async def send_files(self, paths, caption=None) -> None:
        self.calls.append(("send_files", tuple(str(p) for p in paths), caption))
        for _ in paths:
            self._append(text=caption, own=True, media="media")

    async def start_reply(self, message_id: int) -> None:
        self.calls.append(("start_reply", message_id))

    async def click_inline_button(self, message_id: int, index: int) -> None:
        self.calls.append(("click_inline", message_id, index))

    async def click_inline_button_by_text(self, message_id: int, text: str) -> None:
        self.calls.append(("click_inline_text", message_id, text))

    async def vote_poll(self, message_id: int, indexes) -> "PollVoteOutcome":
        self.calls.append(("vote", message_id, tuple(indexes)))
        return PollVoteOutcome(
            selected=list(indexes),
            submitted=True,
            verified=True,
            evidence="voter_avatar",
        )

    async def retract_vote(self, message_id: int) -> "PollVoteOutcome":
        self.calls.append(("retract", message_id))
        return PollVoteOutcome(
            selected=[],
            verified=True,
            evidence="chosen_checkbox",
            retracted=True,
        )

    async def delete_messages(self, ids) -> "DeleteOutcome":
        self.calls.append(("delete", tuple(ids)))
        wanted = set(ids)
        self.messages = [m for m in self.messages if m["id"] not in wanted]
        return DeleteOutcome(deleted=list(ids))

    async def screenshot(self, path: Path) -> None:
        self.screenshots.append(str(path))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"png")

    def _append(self, *, text, own, media="text") -> None:
        self._next_id += 1
        self.messages.append({
            "id": self._next_id,
            "own": own,
            "text": text,
            "media": media,
            "buttons": 0,
        })


async def _open_runner(page: FakeWebPage, **kwargs) -> BrowserRunner:
    runner = BrowserRunner(page, TEST_CHAT_ID, **kwargs)
    await runner.open()
    return runner


# --------------------------------------------------------------------------
# Transport selection
# --------------------------------------------------------------------------


def test_normalize_transport_defaults_and_rejects_unknown():
    assert normalize_transport(None) == "browser"
    assert normalize_transport("") == "browser"
    assert normalize_transport("BROWSER") == "browser"
    with pytest.raises(ValueError):
        normalize_transport("carrier-pigeon")


@pytest.mark.asyncio
async def test_auto_uses_browser_and_has_no_telethon_parameter():
    calls: list[str] = []

    async def browser():
        calls.append("browser")
        return "B"

    opened = await open_transport("auto", open_browser=browser)
    assert opened.name == "browser"
    assert opened.handle == "B"
    assert opened.choice.reason == "browser_auto"
    assert calls == ["browser"]


@pytest.mark.asyncio
async def test_auto_browser_failure_is_typed():
    async def browser():
        raise BrowserUnavailable("cannot open the durable profile")

    with pytest.raises(TransportUnavailable) as info:
        await open_transport("auto", open_browser=browser)
    message = str(info.value)
    assert "browser=BrowserUnavailable" in message


@pytest.mark.asyncio
async def test_telethon_transport_value_is_rejected():
    async def browser_ok():
        return "B"

    with pytest.raises(ValueError):
        await open_transport("telethon", open_browser=browser_ok)


@pytest.mark.asyncio
async def test_explicit_browser_never_probes_anything():
    async def browser_ok():
        return "B"

    opened = await open_transport("browser", open_browser=browser_ok)
    assert opened.name == "browser"
    assert opened.choice.reason == "explicit_browser"


@pytest.mark.asyncio
async def test_browser_login_hint_names_manual_sign_in():
    async def browser():
        raise BrowserLoginRequired("durable profile shows a login screen")

    with pytest.raises(TransportUnavailable) as info:
        await open_transport("auto", open_browser=browser)
    message = str(info.value)
    assert "browser=BrowserLoginRequired" in message
    assert "Sign in manually" in message


# --------------------------------------------------------------------------
# Profile path and CDP rules
# --------------------------------------------------------------------------


def test_default_profile_is_durable_and_outside_repo(monkeypatch):
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    resolved = resolve_browser_profile_dir()
    assert resolved == DEFAULT_BROWSER_PROFILE_DIR.resolve()
    assert not browser_mod._is_inside(resolved, repo_root())
    assert resolved.name == "profile"
    assert resolved.parent.name == "AdminbotE2E"


def test_profile_env_override_is_used(monkeypatch):
    target = DEFAULT_BROWSER_PROFILE_DIR.parent / "custom-browser-profile"
    monkeypatch.setenv(browser_mod.PROFILE_ENV, str(target))
    assert resolve_browser_profile_dir() == target.resolve()


def test_profile_inside_repository_is_refused(monkeypatch):
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(repo_root() / "browser-profile")
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir("tools/browser-profile")


def test_profile_inside_temp_is_refused(monkeypatch):
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(Path(tempfile.gettempdir()) / "tg-profile")


def test_profile_path_that_is_a_file_is_refused():
    candidate = DEFAULT_BROWSER_PROFILE_DIR.parent / f"profile-file-{os.getpid()}.txt"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_text("x", encoding="utf-8")
    try:
        with pytest.raises(SafetyError):
            resolve_browser_profile_dir(candidate)
    finally:
        candidate.unlink(missing_ok=True)


def test_profile_outside_canonical_root_is_refused(monkeypatch):
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    monkeypatch.delenv(browser_mod.E2E_HOME_ENV, raising=False)
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(Path.home() / "personal-chrome-profile")
    system_temp = (
        Path(os.getenv("SystemRoot", r"C:\Windows")) / "Temp" / "e2e-profile"
    )
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(system_temp)


def test_profile_persistence_distinguishes_fresh_and_persisted(tmp_path):
    # tmp_path is inside temp, but this helper only classifies a directory and
    # never launches a browser, so no safety rule applies here.
    assert profile_persistence(None) == "unknown"
    missing = tmp_path / "missing"
    assert profile_persistence(missing) == "fresh"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert profile_persistence(empty) == "fresh"
    (empty / "Local Storage").mkdir()
    assert profile_persistence(empty) == "persisted"


def test_cdp_target_selection_and_validation(monkeypatch):
    monkeypatch.delenv(browser_mod.CDP_ENV, raising=False)
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    target = resolve_browser_target(cdp="http://127.0.0.1:9222")
    assert target.mode == "cdp"
    assert target.cdp_url == "http://127.0.0.1:9222"
    assert target.profile_dir is None
    # A target report never contains the endpoint or a profile path.
    assert "127.0.0.1" not in json.dumps(target.as_dict())

    with pytest.raises(ValueError):
        resolve_browser_target(cdp="http://127.0.0.1:9222", profile="x")
    with pytest.raises(ValueError):
        resolve_browser_target(cdp="ftp://127.0.0.1:9222")
    with pytest.raises(ValueError):
        resolve_browser_target(cdp="not-a-url")

    monkeypatch.setenv(browser_mod.CDP_ENV, "http://127.0.0.1:9333")
    assert resolve_browser_target().mode == "cdp"


def test_persistent_target_uses_profile_rules(monkeypatch):
    monkeypatch.delenv(browser_mod.CDP_ENV, raising=False)
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    target = resolve_browser_target()
    assert target.mode == "persistent"
    assert target.profile_dir == DEFAULT_BROWSER_PROFILE_DIR.resolve()


# --------------------------------------------------------------------------
# Authentication diagnostics
# --------------------------------------------------------------------------


def test_authenticated_composer_is_reported_as_authenticated():
    report = classify_auth(PageState(has_composer=True, ui_variant="a"))
    assert report.state == AUTHENTICATED
    assert report.reason == "composer_visible"


def test_fresh_context_login_screen_is_not_revocation():
    report = classify_auth(PageState(
        has_qr=True,
        storage_present=False,
        profile_persistence=FRESH_CONTEXT,
    ))
    assert report.state == LOGIN_REQUIRED
    assert report.reason == "fresh_context_login_required"


def test_persisted_profile_login_screen_is_flagged_but_not_revoked():
    report = classify_auth(PageState(
        has_login_form=True,
        storage_present=True,
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == LOGIN_REQUIRED
    assert report.reason == "persisted_profile_login_required"
    assert report.state != SERVER_REVOKED


def test_explicit_auth_key_marker_is_server_revoked():
    report = classify_auth(PageState(
        has_qr=True,
        console_lines=("telegram error: AUTH_KEY_UNREGISTERED",),
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == SERVER_REVOKED
    assert report.reason == "explicit_auth_key_unregistered"


def test_logout_notice_is_login_required_with_notice_reason():
    report = classify_auth(PageState(
        has_qr=True,
        notices=("You have logged out of this account",),
        storage_present=False,
        profile_persistence=FRESH_CONTEXT,
    ))
    assert report.state == LOGIN_REQUIRED
    assert "logged_out_notice" in report.reason


def test_auth_report_never_copies_page_text_or_secrets():
    report = classify_auth(PageState(
        has_login_form=True,
        notices=("Code sent to +905341096661", "cookie=secret-value"),
        console_lines=("localStorage dump token-abc-123",),
        storage_present=True,
        profile_persistence=PERSISTED_PROFILE,
    ))
    payload = json.dumps(report.as_dict())
    for secret in ("+905341096661", "cookie", "secret-value", "token-abc-123"):
        assert secret not in payload


def test_unrecognized_page_is_unknown_not_authenticated():
    report = classify_auth(PageState())
    assert report.state == UNKNOWN
    assert report.reason == "unrecognized_page"


def test_unknown_profile_with_empty_storage_is_not_called_fresh():
    report = classify_auth(PageState(
        has_login_form=True,
        storage_present=False,
        profile_persistence=UNKNOWN,
    ))
    assert report.state == LOGIN_REQUIRED
    assert report.reason == "login_required"
    assert report.state != SERVER_REVOKED


def test_security_notice_alone_is_not_logout_or_login_required():
    report = classify_auth(PageState(
        notices=("Someone just got access to your messages!",),
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == SECURITY_NOTICE
    assert report.reason == "security_notice_not_logout"
    assert report.security_notice is True
    assert report.next_action == "dismiss_security_notice_and_verify_composer"
    assert report.state not in {LOGIN_REQUIRED, SERVER_REVOKED}


def test_security_notice_with_composer_is_authenticated():
    report = classify_auth(PageState(
        has_composer=True,
        notices=("Someone just got access to your messages!",),
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == AUTHENTICATED
    assert report.reason == "composer_visible+security_notice"
    assert report.security_notice is True
    assert report.authenticated is True


def test_visible_chat_title_without_composer_is_authenticated():
    report = classify_auth(PageState(
        chat_title=TEST_CHAT_TITLE,
        ui_variant="a",
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == AUTHENTICATED
    assert report.reason == "chat_visible"
    assert report.next_action == "ready"


def test_login_screen_with_security_notice_stays_login_required_not_revoked():
    report = classify_auth(PageState(
        has_login_form=True,
        notices=("Someone just got access to your messages!",),
        profile_persistence=PERSISTED_PROFILE,
    ))
    assert report.state == LOGIN_REQUIRED
    assert report.reason == "persisted_profile_login_required+security_notice"
    assert report.state != SERVER_REVOKED


def test_security_notice_text_is_not_copied_into_report():
    report = classify_auth(PageState(
        notices=("Someone just got access to your messages!",),
        console_lines=("device=Pixel serial=secret-imei",),
    ))
    payload = json.dumps(report.as_dict())
    assert "Someone" not in payload
    assert "secret-imei" not in payload
    assert report.security_notice is True



@pytest.mark.asyncio
async def test_browser_check_opens_only_the_canonical_chat(monkeypatch):
    page = FakeWebPage()
    closed = {"value": False}

    class FakeSession:
        def __init__(self, *args, **kwargs):
            pass

        async def open(self):
            return page

        async def close(self):
            closed["value"] = True

    monkeypatch.delenv(browser_mod.CDP_ENV, raising=False)
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    monkeypatch.setattr(browser_mod, "BrowserSession", FakeSession)

    report = await check_browser_auth()
    assert report["state"] == AUTHENTICATED
    assert report["next_action"] == "ready"
    assert report["security_notice"] is False
    assert ("open_chat", TEST_CHAT_ID) in page.calls
    assert closed["value"] is True

    with pytest.raises(SafetyError):
        await check_browser_auth(chat_id=123)


# --------------------------------------------------------------------------
# BrowserRunner primitives
# --------------------------------------------------------------------------


def test_browser_runner_rejects_foreign_chat_before_adapter_use():
    page = FakeWebPage()
    with pytest.raises(SafetyError):
        BrowserRunner(page, 123)
    assert page.calls == []


@pytest.mark.asyncio
async def test_browser_open_fails_typed_on_login_screen(tmp_path):
    page = FakeWebPage(authenticated=False)
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    with pytest.raises(BrowserLoginRequired):
        await runner.open()
    assert page.calls == [("open_chat", TEST_CHAT_ID)]


@pytest.mark.asyncio
async def test_browser_open_rejects_wrong_chat_title(tmp_path):
    page = FakeWebPage(title="Рабочая конфа")
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    with pytest.raises(BrowserChatMismatch):
        await runner.open()
    assert not [call for call in page.calls if call[0] == "send_text"]


@pytest.mark.asyncio
async def test_browser_open_requires_a_visible_title(tmp_path):
    page = FakeWebPage(title=None)
    runner = BrowserRunner(
        page, TEST_CHAT_ID, clock=FakeClock(), screenshot_dir=tmp_path
    )
    with pytest.raises(BrowserChatMismatch):
        await runner.open(timeout=0)


@pytest.mark.asyncio
async def test_browser_open_accepts_title_with_member_subtitle(tmp_path):
    page = FakeWebPage(title=f"{TEST_CHAT_TITLE}\n2 members")
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    await runner.open()
    assert runner.chat_title == TEST_CHAT_TITLE


@pytest.mark.asyncio
async def test_browser_whoami_reports_authentication_not_credentials():
    page = FakeWebPage()
    runner = await _open_runner(page)
    identity = await runner.whoami()
    payload = json.dumps(identity.as_dict())
    assert identity.transport == "browser"
    assert identity.authentication == AUTHENTICATED
    assert identity.chat_title == TEST_CHAT_TITLE
    assert str(TEST_CHAT_ID) in payload


@pytest.mark.asyncio
async def test_browser_send_text_returns_observed_message():
    page = FakeWebPage()
    runner = await _open_runner(page)
    record = await runner.send_text("привет")
    assert isinstance(record, MessageRecord)
    assert record.text == "привет"
    assert record.chat_id == TEST_CHAT_ID
    assert record.sender_id is None
    assert ("send_text", "привет") in page.calls


class _SettlingPage(FakeWebPage):
    """Outgoing bubble first appears with an optimistic id, then settles."""

    def __init__(self):
        super().__init__()
        self.pending = False
        self.reads_after_send = 0

    async def send_text(self, text: str) -> None:
        self.calls.append(("send_text", text))
        self.messages.append({
            "id": 388, "own": True, "text": text, "media": "text", "buttons": 0,
        })
        self.pending = True
        self.reads_after_send = 0

    async def get_dom_messages(self, limit: int = 50) -> list[dict]:
        records = await super().get_dom_messages(limit)
        if self.pending:
            self.reads_after_send += 1
            if self.reads_after_send >= 2:
                for message in self.messages:
                    if message["id"] == 388:
                        message["id"] = 389
                self.pending = False
                records = await super().get_dom_messages(limit)
        return records


class _DuplicateOutPage(FakeWebPage):
    """Two own bubbles carry the same text; only the newest one is the send."""

    async def send_text(self, text: str) -> None:
        self.messages.append({
            "id": 388, "own": True, "text": text, "media": "text", "buttons": 0,
        })
        self.messages.append({
            "id": 389, "own": True, "text": text, "media": "text", "buttons": 0,
        })


@pytest.mark.asyncio
async def test_browser_album_waits_for_all_items_to_render(tmp_path):
    class SlowAlbumPage(FakeWebPage):
        def __init__(self):
            super().__init__()
            self.reads = 0
            self.second_pending = False

        async def send_files(self, paths, caption=None) -> None:
            self.calls.append(
                ("send_files", tuple(str(p) for p in paths), caption)
            )
            self._append(text=caption, own=True, media="media")
            self.second_pending = True

        async def get_dom_messages(self, limit: int = 50) -> list[dict]:
            records = await super().get_dom_messages(limit)
            if self.second_pending:
                self.reads += 1
                if self.reads >= 4:
                    self.second_pending = False
                    self._append(text=None, own=True, media="media")
                    records = await super().get_dom_messages(limit)
            return records

    first = tmp_path / "a.jpg"
    second = tmp_path / "b.jpg"
    first.write_bytes(b"x")
    second.write_bytes(b"x")
    page = SlowAlbumPage()
    runner = await _open_runner(page)

    album = await runner.send_album([first, second], caption="album")
    assert [record.message_id for record in album] == [501, 502]


@pytest.mark.asyncio
async def test_browser_send_correlates_the_settled_message_id():
    page = _SettlingPage()
    runner = await _open_runner(page)
    record = await runner.send_text("hi")
    assert record.message_id == 389
    assert record.text == "hi"


@pytest.mark.asyncio
async def test_browser_send_prefers_the_newest_matching_bubble():
    page = _DuplicateOutPage()
    runner = await _open_runner(page)
    record = await runner.send_text("hi")
    assert record.message_id == 389


@pytest.mark.asyncio
async def test_browser_album_correlation_uses_the_earliest_new_item():
    page = FakeWebPage()
    runner = await _open_runner(page)
    page.messages.extend([
        {"id": 400, "own": True, "text": None, "media": "media", "buttons": 0},
        {"id": 401, "own": True, "text": None, "media": "media", "buttons": 0},
    ])
    record = await runner._await_new_out(399, prefer="earliest")
    assert record.message_id == 400


@pytest.mark.asyncio
async def test_browser_send_text_validates_payload_before_adapter():
    page = FakeWebPage()
    runner = await _open_runner(page)
    with pytest.raises(ValueError):
        await runner.send_text("")
    with pytest.raises(ValueError):
        await runner.send_text("x", parse_mode="HTML")
    assert not [call for call in page.calls if call[0] == "send_text"]


@pytest.mark.asyncio
async def test_browser_send_photo_and_album(tmp_path):
    first = tmp_path / "a.jpg"
    second = tmp_path / "b.jpg"
    first.write_bytes(b"x")
    second.write_bytes(b"x")
    page = FakeWebPage()
    runner = await _open_runner(page)

    photo = await runner.send_photo(first, caption="p")
    assert photo.media_kind == "media"
    assert ("send_files", (str(first),), "p") in page.calls

    for bad in ([first], [first] * 11):
        with pytest.raises(ValueError):
            await runner.send_album(bad)

    album = await runner.send_album([first, second], caption="album")
    assert len(album) == 2
    assert ("send_files", (str(first), str(second)), "album") in page.calls


@pytest.mark.asyncio
async def test_browser_reply_uses_reply_bar_and_media_guard(tmp_path):
    photo = tmp_path / "r.jpg"
    photo.write_bytes(b"x")
    page = FakeWebPage()
    runner = await _open_runner(page)

    await runner.reply_to(42, text="ответ")
    assert ("start_reply", 42) in page.calls
    assert ("send_text", "ответ") in page.calls

    page.calls.clear()
    await runner.reply_to(43, photo=photo, caption="фото")
    assert ("start_reply", 43) in page.calls
    assert ("send_files", (str(photo),), "фото") in page.calls

    with pytest.raises(BrowserUiError):
        await runner.reply_to(44, video=photo)


@pytest.mark.asyncio
async def test_browser_unsupported_primitives_fail_loudly():
    page = FakeWebPage()
    runner = await _open_runner(page)
    for call in (
        runner.edit_message(1, text="x"),
        runner.send_video("v.mp4"),
        runner.send_document("d.pdf"),
        runner.send_voice("v.ogg"),
    ):
        with pytest.raises(BrowserUiError):
            await call
    assert not [call for call in page.calls if call[0] == "send_files"]


@pytest.mark.asyncio
async def test_browser_vote_poll_delegates_and_validates():
    page = FakeWebPage(messages=[
        {"id": 20, "own": False, "text": "poll", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    result = await runner.vote_poll(20, [0, 2])
    assert result == {
        "message_id": 20,
        "options": [0, 2],
        "submitted": True,
        "verified": True,
        "voted": True,
        "changed": False,
        "evidence": "voter_avatar",
        "previous_options": [],
        "retracted": False,
        "revote_allowed": None,
    }
    assert ("vote", 20, (0, 2)) in page.calls

    with pytest.raises(ScenarioError):
        await runner.vote_poll(20, [])
    with pytest.raises(ScenarioError):
        await runner.vote_poll(20, [1, 1])
    with pytest.raises(ScenarioError):
        await runner.vote_poll(999, [0])


@pytest.mark.asyncio
async def test_browser_retract_vote_delegates_and_reports_the_removal():
    page = FakeWebPage(messages=[
        {"id": 20, "own": False, "text": "poll", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    result = await runner.retract_vote(20)
    assert result == {
        "message_id": 20,
        "options": [],
        "submitted": False,
        "verified": True,
        "retracted": True,
        "evidence": "chosen_checkbox",
        "previous_options": [],
        "changed": False,
        "revote_allowed": None,
    }
    assert ("retract", 20) in page.calls

    with pytest.raises(ValueError):
        await runner.retract_vote(0)
    with pytest.raises(ScenarioError):
        await runner.retract_vote(999)


@pytest.mark.asyncio
async def test_browser_retract_vote_refuses_to_claim_an_unverified_removal():
    class UnverifiedRetractPage(FakeWebPage):
        async def retract_vote(self, message_id):
            self.calls.append(("retract", message_id))
            return PollVoteOutcome(
                selected=[],
                verified=False,
                evidence="none",
            )

    page = UnverifiedRetractPage(messages=[
        {"id": 20, "own": False, "text": "poll", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    with pytest.raises(BrowserUiError) as excinfo:
        await runner.retract_vote(20)
    assert "not claiming a retraction" in str(excinfo.value)


@pytest.mark.asyncio
async def test_browser_vote_poll_refuses_to_claim_an_unverified_vote():
    class UnverifiedPollPage(FakeWebPage):
        async def vote_poll(self, message_id, indexes):
            self.calls.append(("vote", message_id, tuple(indexes)))
            return PollVoteOutcome(
                selected=list(indexes),
                submitted=True,
                verified=False,
                evidence="none",
            )

    page = UnverifiedPollPage(messages=[
        {"id": 20, "own": False, "text": "poll", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    with pytest.raises(BrowserUiError) as excinfo:
        await runner.vote_poll(20, [0])
    assert "not claiming a vote" in str(excinfo.value)


@pytest.mark.asyncio
async def test_browser_click_inline_button_validates_index():
    page = FakeWebPage(messages=[
        {"id": 10, "own": False, "text": "card", "media": "text", "buttons": 2},
    ])
    runner = await _open_runner(page)
    result = await runner.click_inline_button(10, 1)
    assert result == {"message_id": 10, "button_index": 1, "clicked": True}
    assert ("click_inline", 10, 1) in page.calls

    for bad in (2, -1):
        with pytest.raises(ScenarioError):
            await runner.click_inline_button(10, bad)
    own_plain = FakeWebPage(messages=[
        {"id": 11, "own": True, "text": "no buttons", "media": "text", "buttons": 0},
    ])
    runner2 = await _open_runner(own_plain)
    with pytest.raises(ScenarioError):
        await runner2.click_inline_button(11, 0)


@pytest.mark.asyncio
async def test_browser_click_by_text_rechecks_the_canonical_chat():
    """The anchor/button path must not bypass the live-chat guard."""
    class WrongChatPage(FakeWebPage):
        async def snapshot(self) -> PageState:
            return PageState(
                url="https://web.telegram.org/a/",
                has_composer=True,
                chat_title="Не та",
                ui_variant="a",
                storage_present=True,
                profile_persistence=PERSISTED_PROFILE,
            )

    page = WrongChatPage(messages=[
        {"id": 10, "own": False, "text": "card", "media": "text", "buttons": 1},
    ])
    runner = BrowserRunner(page, recheck_chat=True)
    with pytest.raises(BrowserChatMismatch):
        await runner.click_inline_button(
            10, button_text="Открыть мини-приложение"
        )
    assert not [
        call for call in page.calls if call[0] == "click_inline_text"
    ]


@pytest.mark.asyncio
async def test_browser_wait_for_message_predicate_since_id_and_timeout():
    page = FakeWebPage(messages=[
        {"id": 10, "own": False, "text": "ответ готов", "media": "text", "buttons": 0},
        {"id": 5, "own": False, "text": "старое", "media": "text", "buttons": 0},
    ])
    clock = FakeClock()

    async def sleep(seconds: float) -> None:
        clock.advance(seconds)

    runner = await _open_runner(page, clock=clock, sleep=sleep)
    record = await runner.wait_for_message(
        query="ответ",
        since_id=7,
        timeout=1,
    )
    assert record.message_id == 10

    with pytest.raises(WaitTimeout):
        await runner.wait_for_message(query="никогда", timeout=1)


@pytest.mark.asyncio
async def test_browser_delete_refuses_foreign_messages():
    page = FakeWebPage(messages=[
        {"id": 1, "own": True, "text": "mine", "media": "text", "buttons": 0},
        {"id": 2, "own": False, "text": "foreign", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    with pytest.raises(ScenarioError):
        await runner.delete_own_messages([1, 2], full_wipe=True)
    assert not [call for call in page.calls if call[0] == "delete"]

    outcome = await runner.delete_own_messages([1], full_wipe=True)
    assert outcome.deleted == [1]
    assert outcome.remaining == []
    assert ("delete", (1,)) in page.calls


@pytest.mark.asyncio
async def test_browser_cleanup_preserves_product_messages_by_default():
    page = FakeWebPage(messages=[
        {"id": 1, "own": True, "text": "request", "media": "text", "buttons": 0},
        {"id": 2, "own": True, "text": "photo", "media": "photo", "buttons": 0},
    ])
    runner = await _open_runner(page)

    with pytest.raises(CleanupRefused):
        await runner.delete_own_messages([1, 2])
    with pytest.raises(CleanupRefused):
        await runner.delete_last_own(limit=2)
    assert not [call for call in page.calls if call[0] == "delete"]


@pytest.mark.asyncio
async def test_browser_delete_reports_ids_that_never_left_the_window():
    page = FakeWebPage(messages=[])
    runner = await _open_runner(page)
    outcome = await runner.delete_own_messages([42])
    assert outcome.deleted == []
    assert outcome.unknown == [42]
    assert not [call for call in page.calls if call[0] == "delete"]


@pytest.mark.asyncio
async def test_browser_delete_rereads_a_still_rendering_message_list():
    class SlowListPage(FakeWebPage):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.reads = 0

        async def get_dom_messages(self, limit: int = 50) -> list[dict]:
            self.reads += 1
            items = list(self.messages)
            if self.reads == 1:
                # The center pane opened before the list finished rendering.
                items = [item for item in items if item["id"] != 184]
            return items[-limit:] if limit and limit > 0 else items

    page = SlowListPage(messages=[
        {"id": 184, "own": True, "text": "poll", "media": "text", "buttons": 0},
        {"id": 185, "own": True, "text": "text", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    outcome = await runner.delete_own_messages([184, 185], full_wipe=True)
    assert outcome.deleted == [184, 185]
    assert outcome.unknown == []
    assert ("delete", (184, 185)) in page.calls


@pytest.mark.asyncio
async def test_browser_delete_reports_an_id_missing_from_the_loaded_window():
    page = FakeWebPage(messages=[
        {"id": 185, "own": True, "text": "text", "media": "text", "buttons": 0},
    ])
    clock = FakeClock()

    async def sleep(seconds: float) -> None:
        clock.advance(seconds)

    runner = await _open_runner(page, clock=clock, sleep=sleep)
    outcome = await runner.delete_own_messages([184, 185], full_wipe=True)
    assert outcome.deleted == [185]
    assert outcome.unknown == [184]
    assert ("delete", (185,)) in page.calls


@pytest.mark.asyncio
async def test_browser_delete_reports_a_stale_bubble_as_not_deleted():
    class StaleDeletePage(FakeWebPage):
        async def delete_messages(self, ids):
            self.calls.append(("delete", tuple(ids)))
            # The click was accepted but the bubble is still visible.
            return DeleteOutcome(deleted=[], remaining=list(ids))

    page = StaleDeletePage(messages=[
        {"id": 7, "own": True, "text": "mine", "media": "text", "buttons": 0},
    ])
    runner = await _open_runner(page)
    outcome = await runner.delete_own_messages([7], full_wipe=True)
    assert outcome.deleted == []
    assert outcome.remaining == [7]


def test_dom_message_ids_are_normalized_from_web_k_virtual_mids():
    # Web K encodes outgoing mids as 2**32 + server id; the harness must
    # report the Bot API/server id that the product database and message links
    # use, otherwise cleanup/vote cannot address the same message.
    assert normalize_message_mid(MESSAGE_ID_OFFSET + 7469) == 7469
    assert normalize_message_mid("7469") == 7469
    assert normalize_message_mid(MESSAGE_ID_OFFSET) is None
    assert normalize_message_mid(2 * MESSAGE_ID_OFFSET + 5) is None
    assert normalize_message_mid(-1) is None
    assert normalize_message_mid("abc") is None

    records = parse_dom_messages([
        {"id": MESSAGE_ID_OFFSET + 7469, "own": True, "text": "a"},
        {"id": 7469, "own": True, "text": "duplicate"},
        {"id": 2 * MESSAGE_ID_OFFSET + 1, "own": False, "text": "ephemeral"},
    ])
    assert [record["id"] for record in records] == [7469]
    assert records[0]["text"] == "a"


@pytest.mark.asyncio
async def test_cdp_recheck_blocks_action_after_chat_change(tmp_path):
    page = FakeWebPage()
    runner = BrowserRunner(
        page, TEST_CHAT_ID, screenshot_dir=tmp_path, recheck_chat=True
    )
    await runner.open()
    page.title = "Рабочая конфа"
    page.calls.clear()
    with pytest.raises(BrowserChatMismatch):
        await runner.send_text("не туда")
    assert not [call for call in page.calls if call[0] == "send_text"]


@pytest.mark.asyncio
async def test_persistent_mode_does_not_pay_for_rechecks(tmp_path):
    page = FakeWebPage()
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    await runner.open()
    page.title = "Другое название"
    record = await runner.send_text("ok")
    assert record.text == "ok"


@pytest.mark.asyncio
async def test_login_screen_failure_writes_no_screenshot(tmp_path):
    page = FakeWebPage(authenticated=False)
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    with pytest.raises(BrowserLoginRequired):
        await runner.open()
    assert page.screenshots == []


@pytest.mark.asyncio
async def test_browser_open_raises_typed_session_revoked(tmp_path):
    revoked = PageState(
        has_qr=True,
        console_lines=("telegram error: AUTH_KEY_UNREGISTERED",),
        profile_persistence=PERSISTED_PROFILE,
    )
    page = FakeWebPage(state=revoked)
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=tmp_path)
    with pytest.raises(BrowserSessionRevoked):
        await runner.open()
    assert page.screenshots == []


def test_require_authenticated_unknown_state_is_typed():
    with pytest.raises(BrowserUiError):
        require_authenticated(classify_auth(PageState()))


@pytest.mark.asyncio
async def test_browser_failure_captures_screenshot_outside_repo(tmp_path):
    page = FakeWebPage(fail_send=True)
    runner = await _open_runner(page, screenshot_dir=tmp_path)
    with pytest.raises(BrowserUiError):
        await runner.send_text("boom")
    assert page.screenshots
    assert Path(page.screenshots[-1]).is_file()
    assert not browser_mod._is_inside(Path(page.screenshots[-1]), repo_root())


def test_browser_screenshot_dir_inside_repo_is_never_written():
    page = FakeWebPage(fail_send=True)
    runner = BrowserRunner(page, TEST_CHAT_ID, screenshot_dir=repo_root() / "shots")

    asyncio.run(_open_runner_then_send(runner))
    assert page.screenshots == []


class _ScreenshotPage:
    """Minimal Playwright-page double for the adapter screenshot contract."""

    url = "https://web.telegram.org/a/"

    def __init__(self, *, write: bool = True, fail_full_page: bool = False):
        self.write = write
        self.fail_full_page = fail_full_page
        self.calls: list[tuple[str, bool]] = []

    async def screenshot(self, path=None, full_page=True, timeout=None,
                         animations=None) -> None:
        self.calls.append((str(path), bool(full_page)))
        if full_page and self.fail_full_page:
            raise TimeoutError("a hung overlay prevented the full-page capture")
        if self.write:
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"png")


@pytest.mark.asyncio
async def test_web_screenshot_writes_a_real_file(tmp_path):
    page = _ScreenshotPage()
    target = tmp_path / "shots" / "manual.png"
    await TelegramWebPage(page).screenshot(target)

    assert target.is_file() and target.stat().st_size > 0
    assert page.calls[0][1] is True


@pytest.mark.asyncio
async def test_web_screenshot_without_a_file_is_a_typed_failure(tmp_path):
    page = _ScreenshotPage(write=False)
    with pytest.raises(BrowserUiError) as excinfo:
        await TelegramWebPage(page).screenshot(tmp_path / "missing.png")
    assert "screenshot was not written" in str(excinfo.value)


@pytest.mark.asyncio
async def test_web_screenshot_falls_back_to_the_viewport(tmp_path):
    page = _ScreenshotPage(fail_full_page=True)
    target = tmp_path / "fallback.png"
    await TelegramWebPage(page).screenshot(target)

    assert target.is_file()
    assert [call[1] for call in page.calls] == [True, False]


@pytest.mark.asyncio
async def test_runner_does_not_report_a_screenshot_it_could_not_write(tmp_path):
    class NoWritePage(FakeWebPage):
        async def screenshot(self, path: Path) -> None:
            self.screenshots.append(str(path))

    page = NoWritePage(fail_send=True)
    runner = await _open_runner(page, screenshot_dir=tmp_path)
    path = await runner.capture_failure_screenshot("silent")

    assert path is None
    assert runner.last_screenshot is None


async def _open_runner_then_send(runner: BrowserRunner) -> None:
    await runner.open()
    with pytest.raises(BrowserUiError):
        await runner.send_text("boom")


# --------------------------------------------------------------------------
# DOM parsing / URLs
# --------------------------------------------------------------------------


def test_parse_dom_messages_dedupes_nested_nodes_and_drops_bad_ids():
    raw = [
        {"id": "10", "own": True, "text": "hi", "media": "text", "buttons": 0},
        {"id": 10, "own": True, "text": "hi", "media": "text", "buttons": 0},
        {"id": "not-a-number", "own": False, "text": "x", "media": "text"},
        {"id": 0, "own": False, "text": "x", "media": "text"},
        {"id": 11, "own": False, "text": "", "media": "media", "buttons": 2},
    ]
    parsed = parse_dom_messages(raw)
    assert [item["id"] for item in parsed] == [10, 11]
    assert parsed[0]["own"] is True
    assert parsed[1]["buttons"] == 2


def test_chat_url_and_variant_detection():
    assert TEST_CHAT_ID == -1005778012842
    assert TEST_CHAT_RAW_PEER_ID == 5778012842
    assert TEST_CHAT_WEB_PEER_ID == -5778012842
    # The Bot API supergroup id is not a valid Telegram Web deep link.
    assert chat_url(TEST_CHAT_ID) == "https://web.telegram.org/a/#-5778012842"
    assert chat_url(TEST_CHAT_ID, "k") == "https://web.telegram.org/k/#-5778012842"
    assert f"#{TEST_CHAT_ID}" not in chat_url(TEST_CHAT_ID)
    # The Bot API id itself is unchanged and still what safety/API calls use.
    assert assert_test_chat(TEST_CHAT_ID) == TEST_CHAT_ID
    assert variant_from_url("https://web.telegram.org/k/#-100") == "k"
    assert variant_from_url("https://web.telegram.org/a/#-100") == "a"
    assert variant_from_url("https://example.com/a/") == "unknown"


def test_web_peer_mapping_is_explicit_and_only_for_the_test_chat():
    from tools.telegram_e2e.telegram_web import web_peer_id

    assert web_peer_id(TEST_CHAT_ID) == TEST_CHAT_WEB_PEER_ID == -5778012842
    # Other numeric ids are passed through unchanged; no arithmetic in handlers.
    assert web_peer_id(-1001234567890) == -1001234567890
    assert web_peer_id(1234567890) == 1234567890


@pytest.mark.asyncio
async def test_open_chat_navigates_to_the_web_peer_deep_link():
    page = FakeDomPage(login_form=False, url="https://web.telegram.org/k/")
    adapter = TelegramWebPage(page, variant="k")
    await adapter.open_chat(TEST_CHAT_ID)
    assert page.goto_calls[-1] == "https://web.telegram.org/k/#-5778012842"
    assert "#-1005778012842" not in page.goto_calls[-1]


@pytest.mark.asyncio
async def test_wait_for_chat_surface_success_by_composer_and_title():
    composer = FakeDomPage(login_form=False)
    composer.counts["#editable-message-text"] = 1
    assert await TelegramWebPage(composer).wait_for_chat_surface(50) is True

    titled = FakeDomPage(login_form=False)
    titled.counts[".ChatInfo .peer-title"] = 1
    titled.texts[".ChatInfo .peer-title"] = TEST_CHAT_TITLE
    assert await TelegramWebPage(titled).wait_for_chat_surface(50) is True


@pytest.mark.asyncio
async def test_wait_for_chat_surface_timeout_and_login_are_false():
    chat_list = FakeDomPage(login_form=False)
    assert await TelegramWebPage(chat_list).wait_for_chat_surface(50) is False
    login = FakeDomPage(login_form=True)
    # A login screen returns immediately: waiting cannot open a chat there.
    assert await TelegramWebPage(login).wait_for_chat_surface(5000) is False


def test_web_peer_id_from_url_exposes_only_numeric_fragments():
    assert web_peer_id_from_url(
        "https://web.telegram.org/k/#-5778012842"
    ) == -5778012842
    assert web_peer_id_from_url(
        "https://web.telegram.org/a/#-1005778012842"
    ) == -1005778012842
    # No fragment, non-numeric fragment, token/query or foreign origin: null.
    assert web_peer_id_from_url("https://web.telegram.org/k/") is None
    assert web_peer_id_from_url(
        "https://web.telegram.org/k/#access_token=secret"
    ) is None
    assert web_peer_id_from_url(
        "https://web.telegram.org/k/#?token=secret"
    ) is None
    assert web_peer_id_from_url(
        "https://web.telegram.org/k/?token=secret#-5778012842"
    ) is None
    assert web_peer_id_from_url("https://example.com/k/#-5778012842") is None
    assert web_peer_id_from_url("https://web.telegram.org/k/#-0") is None


@pytest.mark.asyncio
async def test_snapshot_sanitizes_url_and_exposes_only_numeric_peer_id():
    page = FakeDomPage(
        login_form=False,
        url="https://web.telegram.org/k/#-5778012842",
    )
    page.counts["#editable-message-text"] = 1
    state = await TelegramWebPage(page).snapshot()
    assert state.url == "https://web.telegram.org/k/"
    assert "#" not in state.url
    assert state.peer_id == -5778012842

    token_page = FakeDomPage(
        login_form=False,
        url="https://web.telegram.org/k/#access_token=secret",
    )
    token_state = await TelegramWebPage(token_page).snapshot()
    assert token_state.url == "https://web.telegram.org/k/"
    assert token_state.peer_id is None


def test_safe_page_url_drops_query_and_fragment_tokens():
    safe = safe_page_url(
        "https://web.telegram.org/a/?token=secret#-1005778012842"
    )
    assert safe == "https://web.telegram.org/a/"
    assert "secret" not in safe
    assert "5778012842" not in safe


@pytest.mark.asyncio
async def test_navigation_failure_maps_to_typed_browser_error():
    class NavFail:
        url = ""

        async def goto(self, *args, **kwargs):
            raise TimeoutError("navigation call log with a private URL")

    adapter = TelegramWebPage(NavFail())
    with pytest.raises(BrowserUnavailable) as info:
        await adapter.open_chat(TEST_CHAT_ID)
    message = str(info.value)
    assert "TimeoutError" in message
    assert "private URL" not in message


# --------------------------------------------------------------------------
# Session lifecycle (no real browser)
# --------------------------------------------------------------------------


class FakeLocator:
    def __init__(self, count: int = 0):
        self._count = count

    async def count(self) -> int:
        return self._count


class FakePage:
    def __init__(self, url: str = ""):
        self.url = url
        self.handlers: dict[str, list] = {}
        self.closed = False

    def on(self, event: str, handler) -> None:
        self.handlers.setdefault(event, []).append(handler)

    async def close(self) -> None:
        self.closed = True

    async def goto(self, *args, **kwargs) -> None:
        raise AssertionError("session lifecycle tests must not navigate")


class FakeContext:
    def __init__(self, pages: list[FakePage]):
        self.pages = pages
        self.closed = False
        self.new_page_calls = 0

    async def new_page(self) -> FakePage:
        self.new_page_calls += 1
        page = FakePage()
        self.pages.append(page)
        return page

    async def close(self) -> None:
        self.closed = True


class FakeBrowser:
    def __init__(self, contexts: list[FakeContext]):
        self.contexts = contexts
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self, *, browser=None, context=None):
        self._browser = browser
        self._context = context
        self.launch_args: dict | None = None
        self.connect_calls: list[str] = []
        self.new_context_calls = 0

    async def connect_over_cdp(self, url: str):
        self.connect_calls.append(url)
        return self._browser

    async def launch_persistent_context(self, **kwargs):
        self.launch_args = kwargs
        return self._context


class FakePlaywright:
    def __init__(self, chromium: FakeChromium):
        self.chromium = chromium
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


class FakeStarter:
    def __init__(self, playwright: FakePlaywright):
        self._playwright = playwright

    async def start(self) -> FakePlaywright:
        return self._playwright


def _factory(playwright: FakePlaywright):
    return lambda: FakeStarter(playwright)


@pytest.mark.asyncio
async def test_cdp_session_reuses_existing_context_and_never_closes_browser():
    telegram_page = FakePage("https://web.telegram.org/a/")
    context = FakeContext([telegram_page])
    browser = FakeBrowser([context])
    chromium = FakeChromium(browser=browser)
    pw = FakePlaywright(chromium)

    session = BrowserSession(
        BrowserTarget(mode="cdp", cdp_url="http://127.0.0.1:9222"),
        playwright_factory=_factory(pw),
    )
    adapter = await session.open()
    assert adapter.page is telegram_page
    assert chromium.connect_calls == ["http://127.0.0.1:9222"]
    assert context.new_page_calls == 0
    await session.close()
    assert browser.closed is False
    assert telegram_page.closed is False
    assert pw.stopped is True


@pytest.mark.asyncio
async def test_cdp_without_context_refuses_to_create_one():
    browser = FakeBrowser([])
    chromium = FakeChromium(browser=browser)
    pw = FakePlaywright(chromium)
    session = BrowserSession(
        BrowserTarget(mode="cdp", cdp_url="http://127.0.0.1:9222"),
        playwright_factory=_factory(pw),
    )
    with pytest.raises(BrowserUnavailable):
        await session.open()
    assert pw.stopped is True


@pytest.mark.asyncio
async def test_persistent_session_launches_profile_and_persists_it(tmp_path):
    context = FakeContext([FakePage()])
    chromium = FakeChromium(context=context)
    pw = FakePlaywright(chromium)
    profile = tmp_path / "profile"
    session = BrowserSession(
        BrowserTarget(
            mode="persistent", profile_dir=profile
        ),
        playwright_factory=_factory(pw),
        headless=True,
    )
    await session.open()
    assert chromium.launch_args == {
        "user_data_dir": str(profile),
        "headless": True,
    }
    await session.close()
    assert context.closed is True
    assert pw.stopped is True
    # The profile directory itself is never removed.
    assert profile.is_dir()


@pytest.mark.asyncio
async def test_launch_failure_maps_to_typed_browser_error(tmp_path):
    class BadChromium:
        async def launch_persistent_context(self, **kwargs):
            raise OSError("cannot launch /secret/profile/path")

    class BadPlaywright:
        chromium = BadChromium()

        async def stop(self):
            return None

    class Starter:
        async def start(self):
            return BadPlaywright()

    session = BrowserSession(
        BrowserTarget(mode="persistent", profile_dir=tmp_path / "p"),
        playwright_factory=lambda: Starter(),
    )
    with pytest.raises(BrowserUnavailable) as info:
        await session.open()
    assert "OSError" in str(info.value)
    assert "/secret/profile/path" not in str(info.value)


# --------------------------------------------------------------------------
# Attach mode: use the already-running Chrome, never launch a second one
# --------------------------------------------------------------------------


class AttachPage(FakePage):
    def __init__(self, url: str = "", *, closed: bool = False):
        super().__init__(url)
        self._closed = closed

    def is_closed(self) -> bool:
        return self._closed


class AttachChromium:
    def __init__(self, browser=None, *, connect_error: BaseException | None = None):
        self._browser = browser
        self._connect_error = connect_error
        self.connect_calls: list[dict] = []
        self.launch_calls: list[dict] = []

    async def connect_over_cdp(self, url: str, **kwargs):
        self.connect_calls.append({"url": url, **kwargs})
        if self._connect_error is not None:
            raise self._connect_error
        return self._browser

    async def launch_persistent_context(self, **kwargs):
        self.launch_calls.append(kwargs)
        raise AssertionError("attach mode must never launch a browser")


class AttachPlaywright(FakePlaywright):
    pass


def _attach_session(
    chromium: AttachChromium,
    *,
    cdp: str = "http://127.0.0.1:9222",
) -> BrowserSession:
    return BrowserSession(
        BrowserTarget(mode=MODE_ATTACH, cdp_url=cdp),
        playwright_factory=_factory(AttachPlaywright(chromium)),
    )


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://web.telegram.org/k/", True),
        ("https://web.telegram.org/a/", True),
        (f"https://web.telegram.org/a/#{TEST_CHAT_ID}", True),
        ("https://web.telegram.org/k/#-1005778012842", True),
        ("http://web.telegram.org/k/", False),
        ("https://web.telegram.org/k/settings", False),
        ("https://web.telegram.org/k/#/settings", False),
        ("https://core.telegram.org/bots", False),
        ("https://example.com/", False),
        ("about:blank", False),
    ],
)
def test_attach_surface_is_only_telegram_web_chat(url, expected):
    assert is_telegram_web_surface(url) is expected


def test_attach_cdp_endpoint_is_loopback_only():
    assert validate_attach_cdp("http://127.0.0.1:9222") == "http://127.0.0.1:9222"
    assert validate_attach_cdp("http://localhost:9333") == "http://localhost:9333"
    assert validate_attach_cdp("http://[::1]:9222") == "http://[::1]:9222"
    for bad in (
        "http://10.0.0.5:9222",
        "http://192.168.0.3:9222",
        "https://example.com:9222",
        "http://user:pass@127.0.0.1:9222",
        "http://127.0.0.1:9222/json",
        "http://127.0.0.1:9222/?x=1",
        "not-a-url",
    ):
        with pytest.raises(BrowserAttachConfigError):
            validate_attach_cdp(bad)


@pytest.mark.parametrize(
    "bad",
    [
        "http://127.0.0.1:notaport",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:0",
        "http://127.0.0.1:",
        "http://127.0.0.1",
        "http://[::1:9222",
    ],
)
def test_attach_bad_cdp_port_or_url_is_typed(bad):
    """Every malformed port/URL is a typed startup error, not a raw ValueError."""
    with pytest.raises(BrowserAttachConfigError) as info:
        validate_attach_cdp(bad)
    assert info.value.reason == INVALID_CDP_ENDPOINT
    # The same invariant holds for a directly constructed target: no
    # Playwright import/connection happens before the config check.
    with pytest.raises(BrowserAttachConfigError) as direct:
        BrowserSession(BrowserTarget(mode=MODE_ATTACH, cdp_url=bad))
    assert direct.value.reason == INVALID_CDP_ENDPOINT


@pytest.mark.asyncio
async def test_attach_selects_telegram_page_and_never_launches():
    foreign = AttachPage("https://core.telegram.org/bots")
    telegram = AttachPage("https://web.telegram.org/k/")
    chromium = AttachChromium(
        browser=FakeBrowser([FakeContext([foreign, telegram])])
    )
    session = _attach_session(chromium)
    adapter = await session.open()
    assert adapter.page is telegram
    assert chromium.connect_calls == [
        {"url": "http://127.0.0.1:9222", "timeout": 5000}
    ]
    assert chromium.launch_calls == []
    await session.close()
    # The owner's page is never closed; only our connection stops.
    assert telegram.closed is False
    assert foreign.closed is False


@pytest.mark.asyncio
async def test_attach_refuses_foreign_origin_without_creating_a_tab():
    context = FakeContext([AttachPage("https://core.telegram.org/bots")])
    chromium = AttachChromium(browser=FakeBrowser([context]))
    session = _attach_session(chromium)
    with pytest.raises(BrowserAttachError) as info:
        await session.open()
    assert info.value.reason == FOREIGN_ORIGIN
    assert info.value.next_action
    assert context.new_page_calls == 0
    assert chromium.launch_calls == []


@pytest.mark.asyncio
async def test_attach_with_no_page_is_browser_not_running():
    chromium = AttachChromium(browser=FakeBrowser([FakeContext([])]))
    session = _attach_session(chromium)
    with pytest.raises(BrowserAttachError) as info:
        await session.open()
    assert info.value.reason == BROWSER_NOT_RUNNING
    assert chromium.launch_calls == []


@pytest.mark.asyncio
async def test_attach_unreachable_endpoint_is_typed_and_never_launches():
    chromium = AttachChromium(connect_error=ConnectionRefusedError("closed"))
    session = _attach_session(chromium)
    with pytest.raises(BrowserAttachError) as info:
        await session.open()
    assert info.value.reason == BROWSER_NOT_RUNNING
    assert info.value.next_action
    assert chromium.launch_calls == []
    # A bounded connect timeout, not Playwright's long default.
    assert chromium.connect_calls[0]["timeout"] == 5000


@pytest.mark.asyncio
async def test_attach_page_closed_recovery_relists_cdp_targets():
    first = AttachPage("https://web.telegram.org/k/")
    context = FakeContext([first])
    browser = FakeBrowser([context])
    chromium = AttachChromium(browser=browser)
    session = _attach_session(chromium)
    adapter = await session.open()
    assert adapter.page is first
    first._closed = True
    assert session.is_alive() is False
    await session.close()

    # The owner reopened Telegram Web with the prepared shortcut: the same CDP
    # endpoint now lists a new tab.  Reconnect must re-list targets and pick it.
    reopened = AttachPage("https://web.telegram.org/k/")
    browser.contexts = [FakeContext([reopened])]
    adapter = await session.open()
    assert adapter.page is reopened
    assert len(chromium.connect_calls) == 2
    assert chromium.launch_calls == []
    await session.close()
    assert reopened.closed is False


def test_attach_target_rejects_non_loopback_before_playwright():
    with pytest.raises(BrowserAttachConfigError):
        BrowserSession(
            BrowserTarget(
                mode=MODE_ATTACH,
                cdp_url="http://10.0.0.5:9222",
            )
        )


# --------------------------------------------------------------------------
# Launch configuration: system Chrome/Edge or an explicit binary
# --------------------------------------------------------------------------


def _clear_launch_env(monkeypatch) -> None:
    monkeypatch.delenv(browser_mod.CHANNEL_ENV, raising=False)
    monkeypatch.delenv(browser_mod.EXECUTABLE_ENV, raising=False)


def test_launch_defaults_to_bundled_playwright_chromium(monkeypatch):
    _clear_launch_env(monkeypatch)
    launch = resolve_launch_options()
    assert launch.channel is None
    assert launch.executable is None
    assert launch.channel_label == "none"
    # Nothing extra reaches Playwright: the bundled build stays the default.
    assert launch.launch_kwargs() == {}
    assert launch.as_dict() == {"channel": "none", "executable": None}
    # An explicit "none" is the same as the absent variable.
    assert validate_launch(BrowserLaunch(channel="none")) == BrowserLaunch()


def test_unknown_browser_channel_is_typed_and_never_falls_back(monkeypatch):
    _clear_launch_env(monkeypatch)
    monkeypatch.setenv(browser_mod.CHANNEL_ENV, "firefox")
    with pytest.raises(BrowserLaunchConfigError) as info:
        resolve_launch_options()
    assert info.value.reason == "unknown_channel"
    # The same startup path the gateway uses rejects it before any launch.
    with pytest.raises(BrowserLaunchConfigError):
        resolve_browser_target()
    # A hand-built target cannot smuggle an unknown channel past the session.
    with pytest.raises(BrowserLaunchConfigError):
        BrowserSession(BrowserTarget(
            mode="persistent",
            profile_dir=Path.cwd() / "unused-profile",
            launch=BrowserLaunch(channel="safari"),
        ))


@pytest.mark.asyncio
async def test_channel_is_forwarded_to_playwright(tmp_path, monkeypatch):
    _clear_launch_env(monkeypatch)
    monkeypatch.setenv(browser_mod.CHANNEL_ENV, " Chrome ")
    launch = resolve_launch_options()
    assert launch.channel == "chrome"

    chromium = FakeChromium(context=FakeContext([FakePage()]))
    session = BrowserSession(
        BrowserTarget(
            mode="persistent",
            profile_dir=tmp_path / "profile",
            launch=launch,
        ),
        playwright_factory=_factory(FakePlaywright(chromium)),
        headless=False,
    )
    await session.open()
    try:
        assert chromium.launch_args == {
            "user_data_dir": str(tmp_path / "profile"),
            "headless": False,
            "channel": "chrome",
        }
    finally:
        await session.close()


@pytest.mark.asyncio
async def test_explicit_executable_is_validated_and_forwarded(
    tmp_path, monkeypatch
):
    _clear_launch_env(monkeypatch)
    binary = tmp_path / "chrome.exe"
    binary.write_bytes(b"")
    monkeypatch.setenv(browser_mod.EXECUTABLE_ENV, str(binary))
    launch = resolve_launch_options()
    assert launch.executable == binary.resolve()
    assert launch.channel is None

    chromium = FakeChromium(context=FakeContext([FakePage()]))
    session = BrowserSession(
        BrowserTarget(
            mode="persistent",
            profile_dir=tmp_path / "profile",
            launch=launch,
        ),
        playwright_factory=_factory(FakePlaywright(chromium)),
    )
    await session.open()
    try:
        assert chromium.launch_args["executable_path"] == str(
            binary.resolve()
        )
        # No channel is invented when only the executable was chosen.
        assert "channel" not in chromium.launch_args
    finally:
        await session.close()


@pytest.mark.parametrize(
    "value,reason",
    [
        ("relative/chrome.exe", "executable_not_absolute"),
        ("chrome.exe", "executable_not_absolute"),
    ],
)
def test_relative_executable_is_typed(tmp_path, monkeypatch, value, reason):
    _clear_launch_env(monkeypatch)
    monkeypatch.setenv(browser_mod.EXECUTABLE_ENV, value)
    with pytest.raises(BrowserLaunchConfigError) as info:
        resolve_launch_options()
    assert info.value.reason == reason


def test_missing_executable_is_typed(tmp_path, monkeypatch):
    _clear_launch_env(monkeypatch)
    missing = tmp_path / "no-such-browser.exe"
    monkeypatch.setenv(browser_mod.EXECUTABLE_ENV, str(missing))
    with pytest.raises(BrowserLaunchConfigError) as info:
        resolve_launch_options()
    assert info.value.reason == "executable_missing"
    # The reported error never echoes the filesystem path.
    assert str(missing) not in str(info.value)


def test_target_report_includes_launch_choice(tmp_path, monkeypatch):
    _clear_launch_env(monkeypatch)
    monkeypatch.setenv(browser_mod.CHANNEL_ENV, "msedge")
    target = resolve_browser_target()
    report = target.as_dict()
    assert report["mode"] == "persistent"
    assert report["channel"] == "msedge"
    assert report["executable"] is None
    # Profile and CDP paths still never appear in the report.
    assert str(DEFAULT_BROWSER_PROFILE_DIR) not in json.dumps(report)


# --------------------------------------------------------------------------
# Live auth wiring: profile persistence must reach the snapshot/classifier
# (review r1 finding F1)
# --------------------------------------------------------------------------


class FakeDomNode:
    def __init__(self, page, selector: str, index: int):
        self._page = page
        self._selector = selector
        self._index = index

    async def is_visible(self) -> bool:
        return self._page.counts.get(self._selector, 0) > self._index

    async def inner_text(self) -> str:
        if not await self.is_visible():
            return ""
        return self._page.texts.get(self._selector, "")

    async def count(self) -> int:
        return 0


class FakeDomLocator:
    def __init__(self, page, selector: str):
        self._page = page
        self._selector = selector

    async def count(self) -> int:
        return self._page.counts.get(self._selector, 0)

    def nth(self, index: int) -> FakeDomNode:
        return FakeDomNode(self._page, self._selector, index)


class FakeDomPage:
    """Page stub that renders a login screen and nothing else."""

    def __init__(
        self,
        *,
        login_form: bool = True,
        qr: bool = False,
        storage: bool | None = False,
        url: str = "https://web.telegram.org/a/",
    ):
        self.url = url
        self.counts = {
            "input[name='phone']": 1 if login_form else 0,
            ".auth-pages": 1 if login_form else 0,
            ".qr-container": 1 if qr else 0,
        }
        self.texts: dict[str, str] = {}
        self.storage = storage
        self.goto_calls: list[str] = []

    def on(self, event: str, handler) -> None:
        return None

    def locator(self, selector: str) -> FakeDomLocator:
        return FakeDomLocator(self, selector)

    async def evaluate(self, script: str):
        return self.storage

    async def goto(self, url: str, **kwargs) -> None:
        self.goto_calls.append(url)
        self.url = url


def _profile_in_workspace(name: str) -> Path:
    return DEFAULT_SESSION_DIR / f"{name}-{os.getpid()}"


@pytest.mark.asyncio
async def test_persisted_profile_reaches_snapshot_without_storage(tmp_path):
    profile = _profile_in_workspace("persisted-profile")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    page = FakeDomPage(login_form=True, storage=False)
    context = FakeContext([page])
    pw = FakePlaywright(FakeChromium(context=context))
    session = BrowserSession(
        BrowserTarget(mode="persistent", profile_dir=profile),
        playwright_factory=_factory(pw),
        headless=True,
    )
    try:
        adapter = await session.open()
        state = await adapter.snapshot()
        assert state.profile_persistence == PERSISTED_PROFILE
        assert state.storage_present is False
        report = classify_auth(state)
        assert report.state == LOGIN_REQUIRED
        assert report.reason == "persisted_profile_login_required"
    finally:
        await session.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_new_profile_reports_fresh_context_login_required(tmp_path):
    profile = _profile_in_workspace("fresh-profile")
    page = FakeDomPage(qr=True, login_form=False, storage=False)
    context = FakeContext([page])
    pw = FakePlaywright(FakeChromium(context=context))
    session = BrowserSession(
        BrowserTarget(mode="persistent", profile_dir=profile),
        playwright_factory=_factory(pw),
        headless=True,
    )
    try:
        adapter = await session.open()
        state = await adapter.snapshot()
        assert state.profile_persistence == FRESH_CONTEXT
        assert classify_auth(state).reason == "fresh_context_login_required"
    finally:
        await session.close()
        shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.asyncio
async def test_browser_check_reports_persisted_profile_end_to_end(monkeypatch):
    profile = _profile_in_workspace("check-profile")
    (profile / "Default").mkdir(parents=True, exist_ok=True)
    page = FakeDomPage(login_form=True, storage=False)
    context = FakeContext([page])
    pw = FakePlaywright(FakeChromium(context=context))

    def session_factory(target, **kwargs):
        return BrowserSession(
            target, playwright_factory=_factory(pw), **kwargs
        )

    monkeypatch.setattr(browser_mod, "BrowserSession", session_factory)
    monkeypatch.setattr(
        browser_mod,
        "resolve_browser_target",
        lambda **kwargs: BrowserTarget(mode="persistent", profile_dir=profile),
    )
    try:
        report = await check_browser_auth()
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    assert report["state"] == LOGIN_REQUIRED
    assert report["reason"] == "persisted_profile_login_required"
    assert report["profile_persistence"] == PERSISTED_PROFILE


# --------------------------------------------------------------------------
# Repository guard: any checkout/worktree, not only the running one
# (review r1 finding F2)
# --------------------------------------------------------------------------


def _main_checkout_root() -> Path | None:
    """Main repository root derived from this worktree's ``.git`` file."""
    marker = repo_root() / ".git"
    if marker.is_dir():
        return repo_root()
    if not marker.is_file():
        return None
    try:
        text = marker.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.lower().startswith("gitdir:"):
            raw = line.split(":", 1)[1].strip()
            gitdir = Path(raw)
            if not gitdir.is_absolute():
                gitdir = repo_root() / gitdir
            parts = gitdir.resolve().parts
            for index in range(len(parts) - 1, -1, -1):
                if parts[index] == ".git":
                    return Path(*parts[:index])
    return None


def test_profile_in_main_checkout_is_refused_from_worktree():
    main_root = _main_checkout_root()
    if main_root is None or main_root == repo_root():
        pytest.skip("not running from a linked worktree")
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(main_root / "browser-profile")
    with pytest.raises(SafetyError):
        resolve_browser_profile_dir(main_root / ".cache" / "tg-profile")


def test_profile_in_nested_repository_is_refused():
    nested = DEFAULT_SESSION_DIR / f"nested-repo-{os.getpid()}"
    (nested / ".git").mkdir(parents=True, exist_ok=True)
    try:
        with pytest.raises(SafetyError):
            resolve_browser_profile_dir(nested / "browser-profile")
    finally:
        shutil.rmtree(nested, ignore_errors=True)


def test_profile_outside_repositories_is_accepted():
    candidate = DEFAULT_BROWSER_PROFILE_DIR.parent / f"valid-profile-{os.getpid()}"
    assert resolve_browser_profile_dir(candidate) == candidate.resolve()


def test_telethon_session_path_uses_the_same_repository_guard(monkeypatch):
    from tools.telegram_e2e.client import resolve_session_path

    main_root = _main_checkout_root()
    if main_root is None or main_root == repo_root():
        pytest.skip("not running from a linked worktree")
    monkeypatch.setenv(
        "ADMINBOT_TELEGRAM_SESSION", str(main_root / "lightnight")
    )
    with pytest.raises(SafetyError):
        resolve_session_path()


# --------------------------------------------------------------------------
# CLI wiring
# --------------------------------------------------------------------------


def test_cli_dry_run_browser_plan_does_not_launch(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def boom(*args, **kwargs):
        raise AssertionError("dry-run must not open the browser")

    monkeypatch.setattr(cli, "open_browser_runner", boom)
    monkeypatch.delenv(browser_mod.CDP_ENV, raising=False)
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)

    rc = cli.main(["--dry-run", "--transport", "browser", "send", "--text", "hi"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert '"requested": "browser"' in out
    assert "profile_persistence" in out
    assert "hi" in out
    assert str(DEFAULT_BROWSER_PROFILE_DIR) not in out + err


def test_cli_transport_value_is_validated(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    with pytest.raises(SystemExit) as info:
        cli.main(["--transport", "pigeon", "whoami"])
    assert info.value.code == 2


def test_cli_browser_check_exit_codes_and_redaction(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def report_login(*args, **kwargs):
        return {
            "state": "login_required",
            "reason": "fresh_context_login_required",
            "transport": "browser",
            "mode": "persistent",
            "chat_title": None,
        }

    monkeypatch.setattr(cli, "check_browser_auth", report_login)
    rc = cli.main(["--transport", "browser", "browser-check"])
    out, err = capsys.readouterr()
    assert rc == 3
    assert "fresh_context_login_required" in out + err

    async def report_ok(*args, **kwargs):
        return {"state": "authenticated", "reason": "composer_visible"}

    monkeypatch.setattr(cli, "check_browser_auth", report_ok)
    assert cli.main(["browser-check"]) == 0


def test_cli_browser_check_revoked_returns_exit_4(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def report_revoked(*args, **kwargs):
        return {
            "state": "server_revoked",
            "reason": "explicit_auth_key_unregistered",
        }

    monkeypatch.setattr(cli, "check_browser_auth", report_revoked)
    assert cli.main(["browser-check"]) == 4


def test_cli_browser_check_security_notice_returns_exit_7(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def report_notice(*args, **kwargs):
        return {
            "state": "security_notice",
            "reason": "security_notice_not_logout",
            "security_notice": True,
        }

    monkeypatch.setattr(cli, "check_browser_auth", report_notice)
    assert cli.main(["browser-check"]) == 7
    out, _ = capsys.readouterr()
    assert "security_notice_not_logout" in out


# --------------------------------------------------------------------------
# Diagnosis selector and CLI
# --------------------------------------------------------------------------


def test_plan_diagnosis_never_uses_telethon_when_ready():
    diagnosis = plan_diagnosis(
        telethon_state="authorized",
        browser_state=LOGIN_REQUIRED,
        browser_reason="fresh_context_login_required",
    )
    assert diagnosis.recommended_transport != "use_telethon"
    assert diagnosis.recommended_transport == EMBEDDED_TAB_TOP_LEVEL_ONLY


def test_plan_diagnosis_uses_authenticated_browser_without_claiming_telethon():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_NOT_AUTHORIZED,
        browser_state=AUTHENTICATED,
    )
    assert diagnosis.recommended_transport == USE_BROWSER
    assert diagnosis.next_action == "ready"
    assert diagnosis.embedded_tab_top_level_only is False


def test_plan_diagnosis_never_reports_bare_login_required():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_NOT_AUTHORIZED,
        browser_state=LOGIN_REQUIRED,
        browser_reason="persisted_profile_login_required",
    )
    assert diagnosis.recommended_transport == EMBEDDED_TAB_TOP_LEVEL_ONLY
    assert diagnosis.embedded_tab_top_level_only is True
    assert diagnosis.browser_reason == "persisted_profile_login_required"
    assert "subagent" in diagnosis.message
    assert "Do not reset" in diagnosis.message


def test_plan_diagnosis_revocation_requires_an_explicit_marker():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_NOT_AUTHORIZED,
        browser_state=SERVER_REVOKED,
    )
    assert diagnosis.recommended_transport == REAUTHORIZE_ACCOUNT
    assert diagnosis.embedded_tab_top_level_only is False
    assert "not inferred" in diagnosis.message


def test_plan_diagnosis_security_notice_is_not_logout():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_NOT_AUTHORIZED,
        browser_state=SECURITY_NOTICE,
    )
    assert diagnosis.next_action == DISMISS_SECURITY_NOTICE
    assert diagnosis.security_notice is True
    assert "not a logout" in diagnosis.message


def test_plan_diagnosis_missing_credentials_is_not_a_browser_branch():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_CREDENTIALS_MISSING,
        browser_state=BROWSER_UNAVAILABLE,
    )
    assert diagnosis.recommended_transport != "configure_telethon_credentials"
    assert "telethon" not in diagnosis.message.lower()


def test_cli_diagnose_reports_embedded_guidance(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def browser_probe(args):
        return LOGIN_REQUIRED, "persisted_profile_login_required", False

    monkeypatch.setattr(cli, "_probe_browser_state", browser_probe)

    rc = cli.main(["diagnose"])
    out, err = capsys.readouterr()
    assert rc == 0
    payload = json.loads(out)
    assert payload["recommended_transport"] == "start_browser_runner"
    assert payload["browser_reason"] == "persisted_profile_login_required"
    assert "Telegram Web runner" in payload["message"]
    assert "Telethon" in payload["message"]


def test_cli_diagnose_uses_authenticated_browser(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def browser_probe(args):
        return AUTHENTICATED, "composer_visible", False

    monkeypatch.setattr(cli, "_probe_browser_state", browser_probe)

    assert cli.main(["diagnose"]) == 0
    out, _ = capsys.readouterr()
    assert '"use_browser"' in out
    assert "use_telethon" not in out


def test_cli_diagnose_skip_browser_does_not_open_browser(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def browser_must_not_open(*args, **kwargs):
        raise AssertionError("--skip-browser must not open the browser")

    monkeypatch.setattr(cli, "check_browser_auth", browser_must_not_open)

    rc = cli.main(["diagnose", "--skip-browser"])
    out, _ = capsys.readouterr()
    assert rc == 0
    payload = json.loads(out)
    assert payload["browser_checked"] is False
    assert payload["browser_state"] == "not_checked"


def test_cli_browser_send_uses_browser_transport(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    page = FakeWebPage()
    runner = BrowserRunner(page, TEST_CHAT_ID)
    asyncio.run(runner.open())

    class FakeSession:
        def __init__(self):
            self.closed = False

        async def close(self):
            self.closed = True

    session = FakeSession()

    async def open_browser(*args, **kwargs):
        return runner, session

    async def telethon_must_not_run(*args, **kwargs):
        raise AssertionError("browser transport must not connect Telethon")

    monkeypatch.setattr(cli, "open_browser_runner", open_browser)

    rc = cli.main(["--transport", "browser", "send", "--text", "hello"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "hello" in out
    assert session.closed is True


def test_cli_redacts_browser_profile_and_cdp_credentials(monkeypatch):
    import tools.telegram_e2e.__main__ as cli

    profile = DEFAULT_BROWSER_PROFILE_DIR.parent / "redact-profile"
    monkeypatch.setenv(browser_mod.PROFILE_ENV, str(profile))
    monkeypatch.delenv(browser_mod.CDP_ENV, raising=False)

    text = f"profile={profile}"
    redacted = cli._redact(text)
    assert str(profile) not in redacted
    assert "<redacted>" in redacted

    monkeypatch.setenv(
        browser_mod.CDP_ENV, "http://cdpuser:cdppass@127.0.0.1:9222"
    )
    monkeypatch.setattr(cli, "resolve_browser_profile_dir", lambda *a: Path("/x"))
    text = "http://cdpuser:cdppass@127.0.0.1:9222 cdpuser cdppass"
    redacted = cli._redact(text)
    for secret in ("cdpuser", "cdppass", "9222"):
        assert secret not in redacted
    assert "<redacted>" in redacted


def test_require_authenticated_security_notice_is_not_auth():
    report = classify_auth(
        PageState(notices=("Someone just got access to your messages!",))
    )
    assert report.state == SECURITY_NOTICE
    with pytest.raises(BrowserUiError) as info:
        require_authenticated(report)
    assert "not a logout" in str(info.value)


def test_chat_visible_with_logout_notice_is_not_authenticated():
    report = classify_auth(
        PageState(
            chat_title="Тестовая",
            notices=("You have logged out of your account",),
            ui_variant="a",
        )
    )
    assert report.state != AUTHENTICATED
    assert report.state == UNKNOWN


def test_plan_diagnosis_telethon_revoked_never_recommends_mtproto():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_REVOKED,
        browser_state=LOGIN_REQUIRED,
        browser_reason="persisted_profile_login_required",
    )
    assert diagnosis.recommended_transport != "reauthorize_test_account"
    assert "telethon" not in diagnosis.message.lower()


def test_plan_diagnosis_missing_credentials_uses_fix_credentials_branch():
    diagnosis = plan_diagnosis(
        telethon_state=TELE_CREDENTIALS_MISSING,
        browser_state=BROWSER_UNAVAILABLE,
    )
    assert diagnosis.recommended_transport != "configure_telethon_credentials"
    assert "telethon" not in diagnosis.message.lower()


def test_diagnose_fresh_profile_is_reported_without_creating_it(monkeypatch):
    import uuid

    import tools.telegram_e2e.__main__ as cli
    from tools.telegram_e2e.client import DEFAULT_SESSION_DIR

    # The durable profile must live outside the repo and outside temp, so a
    # unique path under the workflow data dir is used and merely inspected.
    profile = DEFAULT_BROWSER_PROFILE_DIR.parent / f"fresh-diagnose-{uuid.uuid4().hex}"
    monkeypatch.setenv(cli.PROFILE_ENV, str(profile))

    async def boom(*args, **kwargs):
        raise AssertionError(
            "diagnose must not launch a browser for a fresh persistent profile"
        )

    monkeypatch.setattr(cli, "check_browser_auth", boom)
    args = types.SimpleNamespace(
        skip_browser=False,
        cdp=None,
        browser_profile=None,
        browser_headless=None,
    )
    state, reason, notice = asyncio.run(cli._probe_browser_state(args))

    assert state == LOGIN_REQUIRED
    assert reason == "fresh_context_login_required"
    assert notice is False
    assert not profile.exists()
