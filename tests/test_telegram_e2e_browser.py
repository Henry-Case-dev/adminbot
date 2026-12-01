"""Contract tests for the browser transport and transport selection.

No browser, no Playwright, no network: the transport decision, profile rules,
auth classification, redaction and runner orchestration are exercised through
fakes.  Live Telegram Web behaviour is never faked as a result.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path

import pytest
from tools.telegram_e2e import browser as browser_mod
from tools.telegram_e2e.browser import (
    DEFAULT_BROWSER_PROFILE_DIR,
    BrowserRunner,
    BrowserSession,
    BrowserTarget,
    check_browser_auth,
    profile_persistence,
    resolve_browser_profile_dir,
    resolve_browser_target,
)
from tools.telegram_e2e.browser_auth import (
    AUTHENTICATED,
    FRESH_CONTEXT,
    LOGIN_REQUIRED,
    PERSISTED_PROFILE,
    SERVER_REVOKED,
    UNKNOWN,
    PageState,
    classify_auth,
)
from tools.telegram_e2e.client import DEFAULT_SESSION_DIR, repo_root
from tools.telegram_e2e.errors import (
    BrowserChatMismatch,
    BrowserLoginRequired,
    BrowserUiError,
    BrowserUnavailable,
    SafetyError,
    ScenarioError,
    TransportUnavailable,
    WaitTimeout,
)
from tools.telegram_e2e.runner import MessageRecord
from tools.telegram_e2e.safety import TEST_CHAT_ID, TEST_CHAT_TITLE
from tools.telegram_e2e.telegram_web import (
    TelegramWebPage,
    chat_url,
    parse_dom_messages,
    safe_page_url,
    variant_from_url,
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
    ):
        self.title = title
        self.authenticated = authenticated
        self.messages = list(messages or [])
        self.fail_send = fail_send
        self.calls: list[tuple] = []
        self.screenshots: list[str] = []
        self._next_id = 500

    async def open_chat(self, chat_id: int) -> None:
        self.calls.append(("open_chat", chat_id))

    async def snapshot(self) -> PageState:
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

    async def delete_messages(self, ids) -> list[int]:
        self.calls.append(("delete", tuple(ids)))
        wanted = set(ids)
        self.messages = [m for m in self.messages if m["id"] not in wanted]
        return list(ids)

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
    assert normalize_transport(None) == "auto"
    assert normalize_transport("") == "auto"
    assert normalize_transport("BROWSER") == "browser"
    with pytest.raises(ValueError):
        normalize_transport("carrier-pigeon")


@pytest.mark.asyncio
async def test_auto_prefers_working_telethon():
    calls: list[str] = []

    async def telethon():
        calls.append("telethon")
        return "T"

    async def browser():
        calls.append("browser")
        return "B"

    opened = await open_transport(
        "auto", open_telethon=telethon, open_browser=browser
    )
    assert opened.name == "telethon"
    assert opened.handle == "T"
    assert opened.choice.reason == "telethon_available"
    assert calls == ["telethon"]


@pytest.mark.asyncio
async def test_auto_falls_back_to_browser_with_bounded_probe():
    async def telethon():
        raise OSError("cannot open /secret/session/path")

    async def browser():
        return "B"

    opened = await open_transport(
        "auto", open_telethon=telethon, open_browser=browser
    )
    assert opened.name == "browser"
    assert opened.handle == "B"
    assert opened.choice.reason == "telethon_unavailable_browser_fallback"
    assert opened.choice.telethon_error == "OSError"
    # Third-party exception text could carry the session path; it is not
    # copied into the decision.
    assert "/secret/session/path" not in json.dumps(opened.choice.as_dict())


@pytest.mark.asyncio
async def test_auto_times_out_telethon_then_uses_browser():
    async def telethon():
        await asyncio.sleep(0.2)
        return "T"

    async def browser():
        return "B"

    opened = await open_transport(
        "auto",
        open_telethon=telethon,
        open_browser=browser,
        probe_timeout=0.01,
    )
    assert opened.name == "browser"
    assert opened.choice.telethon_error == "timeout"


@pytest.mark.asyncio
async def test_auto_reports_both_failures_without_leaking_paths():
    async def telethon():
        raise OSError("/private/session-dir")

    async def browser():
        raise BrowserUnavailable("/private/profile-dir")

    with pytest.raises(TransportUnavailable) as info:
        await open_transport(
            "auto", open_telethon=telethon, open_browser=browser
        )
    message = str(info.value)
    assert "telethon=OSError" in message
    assert "browser=BrowserUnavailable" in message
    assert "/private/session-dir" not in message
    assert "/private/profile-dir" not in message


@pytest.mark.asyncio
async def test_explicit_transport_never_falls_back():
    async def telethon():
        raise OSError("down")

    async def browser_must_not_run():
        raise AssertionError("explicit telethon must not open the browser")

    with pytest.raises(OSError):
        await open_transport(
            "telethon",
            open_telethon=telethon,
            open_browser=browser_must_not_run,
        )

    async def telethon_unused():
        raise AssertionError("explicit browser must not probe telethon")

    async def browser_ok():
        return "B"

    opened = await open_transport(
        "browser", open_telethon=telethon_unused, open_browser=browser_ok
    )
    assert opened.name == "browser"
    assert opened.choice.reason == "explicit_browser"


# --------------------------------------------------------------------------
# Profile path and CDP rules
# --------------------------------------------------------------------------


def test_default_profile_is_durable_and_outside_repo(monkeypatch):
    monkeypatch.delenv(browser_mod.PROFILE_ENV, raising=False)
    resolved = resolve_browser_profile_dir()
    assert resolved == DEFAULT_BROWSER_PROFILE_DIR.resolve()
    assert not browser_mod._is_inside(resolved, repo_root())
    assert resolved.name == "browser-profile"


def test_profile_env_override_is_used(monkeypatch):
    target = DEFAULT_SESSION_DIR / "custom-browser-profile"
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
    candidate = DEFAULT_SESSION_DIR / f"profile-file-{os.getpid()}.txt"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_text("x", encoding="utf-8")
    try:
        with pytest.raises(SafetyError):
            resolve_browser_profile_dir(candidate)
    finally:
        candidate.unlink(missing_ok=True)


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
        runner.vote_poll(1, [0]),
        runner.send_video("v.mp4"),
        runner.send_document("d.pdf"),
        runner.send_voice("v.ogg"),
    ):
        with pytest.raises(BrowserUiError):
            await call
    assert not [call for call in page.calls if call[0] == "send_files"]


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
        await runner.delete_own_messages([1, 2])
    assert not [call for call in page.calls if call[0] == "delete"]

    deleted = await runner.delete_own_messages([1])
    assert deleted == [1]
    assert ("delete", (1,)) in page.calls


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
    assert chat_url(TEST_CHAT_ID) == f"https://web.telegram.org/a/#{TEST_CHAT_ID}"
    assert chat_url(TEST_CHAT_ID, "k").startswith("https://web.telegram.org/k/#")
    assert variant_from_url("https://web.telegram.org/k/#-100") == "k"
    assert variant_from_url("https://web.telegram.org/a/#-100") == "a"
    assert variant_from_url("https://example.com/a/") == "unknown"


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
    assert chromium.launch_args["user_data_dir"] == str(profile)
    assert chromium.launch_args["headless"] is True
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
# CLI wiring
# --------------------------------------------------------------------------


def test_cli_dry_run_browser_plan_does_not_launch(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    async def boom(*args, **kwargs):
        raise AssertionError("dry-run must not open the browser")

    monkeypatch.setattr(cli, "open_browser_runner", boom)
    monkeypatch.setattr(cli, "connect_client", boom)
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
    monkeypatch.setattr(cli, "connect_client", telethon_must_not_run)

    rc = cli.main(["--transport", "browser", "send", "--text", "hello"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "hello" in out
    assert session.closed is True


def test_cli_redacts_browser_profile_and_cdp_credentials(monkeypatch):
    import tools.telegram_e2e.__main__ as cli

    profile = DEFAULT_SESSION_DIR / "redact-profile"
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
