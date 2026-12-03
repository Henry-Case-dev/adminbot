"""Contract tests for the permanent Telegram E2E harness.

No network and no Telethon installation: the runner primitives are exercised
against a fake client that records the calls Telethon would receive.
"""
from __future__ import annotations

import asyncio
import builtins
import json
import logging
import sqlite3
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.telegram_e2e import client as client_mod
from tools.telegram_e2e.adminbot_checks import (
    read_bot_outputs,
    read_media_assets,
    read_worker_budget,
    worker_budget_sql,
)
from tools.telegram_e2e.client import (
    build_client,
    connect_client,
    repo_root,
    resolve_session_path,
    retry_flood_wait,
)
from tools.telegram_e2e.errors import (
    ChecksUnavailable,
    FloodWaitExceeded,
    NotAuthorized,
    SafetyError,
    ScenarioError,
    SessionRevoked,
    TelethonUnavailable,
    WaitTimeout,
)
from tools.telegram_e2e.runner import (
    MessageRecord,
    Scenario,
    TelegramRunner,
    run_scenario_spec,
)
from tools.telegram_e2e.safety import (
    TEST_CHAT_ID,
    TEST_CHAT_RAW_PEER_ID,
    assert_test_chat,
)

class FloodWaitError(Exception):
    def __init__(self, seconds: float):
        super().__init__(f"flood {seconds}")
        self.seconds = seconds


class AuthKeyUnregisteredError(Exception):
    pass


class FakeUser:
    def __init__(self, user_id: int = 999, username: str = "lightnight"):
        self.id = user_id
        self.username = username
        self.first_name = "Light"
        self.last_name = "Night"


class FakeMessage:
    def __init__(
        self,
        message_id: int = 1,
        *,
        text: str | None = None,
        sender_id: int | None = 999,
        chat_id: int = TEST_CHAT_ID,
        photo=None,
        video=None,
        voice=None,
        audio=None,
        gif=None,
        sticker=None,
        document=None,
        poll=None,
        buttons=None,
        click_returns_none: bool = False,
    ):
        self.id = message_id
        self.message = text
        self.date = datetime(2026, 12, 2, tzinfo=timezone.utc)
        self.sender_id = sender_id
        self.chat_id = chat_id
        self.photo = photo
        self.video = video
        self.voice = voice
        self.audio = audio
        self.gif = gif
        self.sticker = sticker
        self.document = document
        self.poll = poll
        self.buttons = buttons
        self.click_returns_none = click_returns_none
        self.click_calls: list[int] = []

    async def click(self, i=None, j=None, **kwargs):
        self.click_calls.append(i)
        if self.click_returns_none:
            return None
        return FakeMessage(self.id + 1000, text="clicked")


class FakeClient:
    def __init__(self):
        self.calls: list[dict] = []
        self.me = FakeUser()
        self.messages: list[FakeMessage] = []
        self.get_messages_handler = None
        self.send_message_error: Exception | None = None
        self.send_file_error: Exception | None = None
        self.edit_message_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.next_id = 1000

    def _record(self, method: str, *args, **kwargs) -> dict:
        call = {"method": method, "args": args, "kwargs": kwargs}
        self.calls.append(call)
        return call

    def _make(self, *, text=None, chat_id=TEST_CHAT_ID, media=None) -> FakeMessage:
        message = FakeMessage(
            self.next_id,
            text=text,
            sender_id=self.me.id,
            chat_id=chat_id,
            photo=media if media == "photo" else None,
            video=media if media == "video" else None,
            voice=media if media == "voice" else None,
            document=media if media == "document" else None,
        )
        self.next_id += 1
        self.messages.insert(0, message)
        return message

    async def send_message(self, entity, text, **kwargs):
        call = self._record("send_message", entity, text, **kwargs)
        if self.send_message_error:
            raise self.send_message_error
        result = self._make(text=text, chat_id=entity)
        call["result"] = result
        return result

    async def send_file(self, entity, file, **kwargs):
        call = self._record("send_file", entity, file, **kwargs)
        if self.send_file_error:
            raise self.send_file_error
        if isinstance(file, list):
            result = [
                self._make(text=kwargs.get("caption"), chat_id=entity,
                           media="document")
                for _ in file
            ]
        else:
            result = self._make(text=kwargs.get("caption"), chat_id=entity,
                                media="document")
        call["result"] = result
        return result

    async def edit_message(self, entity, message_id, text, **kwargs):
        call = self._record("edit_message", entity, message_id, text, **kwargs)
        if self.edit_message_error:
            raise self.edit_message_error
        result = self._make(text=text, chat_id=entity)
        call["result"] = result
        return result

    async def delete_messages(self, entity, ids, **kwargs):
        call = self._record("delete_messages", entity, ids, **kwargs)
        if self.delete_error:
            raise self.delete_error
        call["result"] = True
        return True

    async def get_messages(self, entity, **kwargs):
        self._record("get_messages", entity, **kwargs)
        if self.get_messages_handler is not None:
            return self.get_messages_handler(kwargs)
        ids = kwargs.get("ids")
        if ids is not None:
            wanted = {ids} if isinstance(ids, int) else set(ids)
            return [m for m in self.messages if m.id in wanted]
        limit = kwargs.get("limit")
        return self.messages[:limit] if limit is not None else self.messages

    async def get_me(self):
        self._record("get_me")
        return self.me

    async def get_input_entity(self, entity):
        self._record("get_input_entity", entity)
        return SimpleNamespace(peer=entity)

    async def __call__(self, request):
        call = self._record("request", request)
        call["result"] = True
        return True


def _runner(client: FakeClient, **kwargs) -> TelegramRunner:
    return TelegramRunner(client, TEST_CHAT_ID, **kwargs)


def test_assert_test_chat_accepts_only_canonical_id():
    assert assert_test_chat(TEST_CHAT_ID) == TEST_CHAT_ID
    assert assert_test_chat(str(TEST_CHAT_ID)) == TEST_CHAT_ID
    for bad in (TEST_CHAT_RAW_PEER_ID, 123, None, "not-a-chat"):
        with pytest.raises(SafetyError):
            assert_test_chat(bad)


def test_runner_rejects_foreign_chat_before_any_client_call():
    client = FakeClient()
    with pytest.raises(SafetyError):
        TelegramRunner(client, 123)
    assert client.calls == []


@pytest.mark.asyncio
async def test_send_text_builds_telethon_call_and_returns_structure():
    client = FakeClient()
    runner = _runner(client)

    record = await runner.send_text("hello", reply_to=7, parse_mode="HTML")

    assert record.message_id == 1000
    assert record.text == "hello"
    assert record.media_kind == "text"
    assert record.chat_id == TEST_CHAT_ID
    call = client.calls[0]
    assert call["method"] == "send_message"
    assert call["args"] == (TEST_CHAT_ID, "hello")
    assert call["kwargs"] == {"reply_to": 7, "parse_mode": "HTML"}


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_runner_does_not_log_payload_or_credentials(caplog, monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash-secret")
    client = FakeClient()
    runner = _runner(client)

    with caplog.at_level(logging.DEBUG):
        await runner.send_text("private-message")

    assert "private-message" not in caplog.text
    assert "hash-secret" not in caplog.text


@pytest.mark.asyncio
async def test_media_primitives_set_expected_send_file_flags(tmp_path):
    photo = tmp_path / "photo.jpg"
    video = tmp_path / "video.mp4"
    document = tmp_path / "doc.pdf"
    voice = tmp_path / "voice.ogg"
    for path in (photo, video, document, voice):
        path.write_bytes(b"x")

    client = FakeClient()
    runner = _runner(client)

    await runner.send_photo(photo, caption="p")
    await runner.send_video(video)
    await runner.send_document(document)
    await runner.send_voice(voice)

    calls = [c for c in client.calls if c["method"] == "send_file"]
    assert len(calls) == 4
    assert calls[0]["args"][1] == str(photo)
    assert calls[0]["kwargs"]["force_document"] is False
    assert calls[0]["kwargs"]["caption"] == "p"
    assert calls[1]["kwargs"]["supports_streaming"] is True
    assert calls[2]["kwargs"]["force_document"] is True
    assert calls[3]["kwargs"]["voice_note"] is True


@pytest.mark.asyncio
async def test_send_album_enforces_2_to_10_and_sends_list(tmp_path):
    first = tmp_path / "a.jpg"
    second = tmp_path / "b.jpg"
    first.write_bytes(b"x")
    second.write_bytes(b"x")
    client = FakeClient()
    runner = _runner(client)

    with pytest.raises(ValueError):
        await runner.send_album([first])
    with pytest.raises(ValueError):
        await runner.send_album([first] * 11)
    assert client.calls == []

    records = await runner.send_album([first, second], caption="album")
    assert len(records) == 2
    call = client.calls[0]
    assert call["method"] == "send_file"
    assert call["args"][1] == [str(first), str(second)]
    assert call["kwargs"]["caption"] == "album"


@pytest.mark.asyncio
async def test_reply_to_text_and_media(tmp_path):
    photo = tmp_path / "reply.jpg"
    photo.write_bytes(b"x")
    client = FakeClient()
    runner = _runner(client)

    await runner.reply_to(42, text="text reply")
    await runner.reply_to(43, photo=photo, caption="photo reply")

    text_call, media_call = client.calls
    assert text_call["method"] == "send_message"
    assert text_call["kwargs"]["reply_to"] == 42
    assert media_call["method"] == "send_file"
    assert media_call["args"][1] == str(photo)
    assert media_call["kwargs"]["reply_to"] == 43
    assert media_call["kwargs"]["caption"] == "photo reply"

    with pytest.raises(ValueError):
        await runner.reply_to(1, photo=photo, video=photo)


class ButtonStub:
    def __init__(self, text: str):
        self.text = text


def _nested_buttons():
    # Real Telethon ``Message.buttons`` shape: list of rows of buttons.
    return [
        [ButtonStub("one"), ButtonStub("two")],
        [ButtonStub("three")],
    ]


@pytest.mark.asyncio
async def test_edit_message_and_click_inline_button_uses_flat_index():
    client = FakeClient()
    raw = FakeMessage(5, text="old", buttons=_nested_buttons())
    client.messages = [raw]
    runner = _runner(client)

    edited = await runner.edit_message(5, text="new")
    assert edited.text == "new"
    assert client.calls[0]["method"] == "edit_message"
    assert client.calls[0]["args"] == (TEST_CHAT_ID, 5, "new")

    # Telethon's ``Message.click(i=N)`` addresses the flat sequence across all
    # rows: 0 and 1 are row 0, 2 is the first (and only) button of row 1.
    for flat_index in (0, 1, 2):
        result = await runner.click_inline_button(5, button_index=flat_index)
        assert result["clicked"] is True
        assert result["button_index"] == flat_index

    assert raw.click_calls == [0, 1, 2]

    # Out-of-range (total buttons = 3) and negative indexes are rejected
    # before any click reaches Telethon.
    for bad in (3, 4, -1):
        with pytest.raises(ScenarioError):
            await runner.click_inline_button(5, button_index=bad)
    assert raw.click_calls == [0, 1, 2]

    no_buttons = FakeMessage(6)
    client.messages = [no_buttons]
    with pytest.raises(ScenarioError):
        await runner.click_inline_button(6)


@pytest.mark.asyncio
async def test_click_inline_button_reports_none_result_honestly():
    client = FakeClient()
    raw = FakeMessage(
        8, buttons=[[ButtonStub("url")]], click_returns_none=True
    )
    client.messages = [raw]
    runner = _runner(client)

    result = await runner.click_inline_button(8, button_index=0)

    assert result["clicked"] is False
    assert result["result"] is None
    assert raw.click_calls == [0]


@pytest.mark.asyncio
async def test_click_inline_button_rejects_flat_list_shape():
    client = FakeClient()
    # A flat list is *not* Telethon's contract; reject it instead of silently
    # counting buttons as rows.
    raw = FakeMessage(9, buttons=[ButtonStub("flat")])
    client.messages = [raw]
    runner = _runner(client)

    with pytest.raises(ScenarioError):
        await runner.click_inline_button(9, button_index=0)
    assert raw.click_calls == []


class StrictSendVoteRequest:
    """Stand-in mirroring Telethon's real ``Vector<bytes>`` contract.

    Telethon's ``SendVoteRequest._bytes()`` serializes each option with
    ``serialize_bytes``, which accepts only ``bytes``/``str`` and raises
    ``TypeError`` for an ``int``.  Enforcing the same rule here means the test
    fails if the runner passes answer indexes instead of option bytes.
    """

    def __init__(self, *, peer, msg_id, options):
        self.peer = peer
        self.msg_id = msg_id
        self.options = options

    def _bytes(self):
        parts = [b"vote"]
        for option in self.options:
            if isinstance(option, str):
                parts.append(option.encode("utf-8"))
            elif isinstance(option, bytes):
                parts.append(b"\x01" + option)
            else:
                raise TypeError(
                    f"bytes or str expected, not {type(option)!r}"
                )
        return b"".join(parts)


def _install_fake_telethon(monkeypatch, request_cls=StrictSendVoteRequest):
    """Expose a strict ``SendVoteRequest`` on the lazy-import path.

    The runner still calls its real ``_build_send_vote_request``; only the
    optional ``telethon`` package object it imports is provided by the test.
    """
    telethon = types.ModuleType("telethon")
    tl = types.ModuleType("telethon.tl")
    functions = types.ModuleType("telethon.tl.functions")
    messages = types.ModuleType("telethon.tl.functions.messages")
    messages.SendVoteRequest = request_cls
    telethon.tl = tl
    tl.functions = functions
    functions.messages = messages
    monkeypatch.setitem(sys.modules, "telethon", telethon)
    return request_cls


def _poll_message(message_id: int, options: list):
    answers = [
        SimpleNamespace(option=option, text=f"answer {index}")
        for index, option in enumerate(options)
    ]
    poll_media = SimpleNamespace(
        poll=SimpleNamespace(answers=answers), results=None
    )
    return FakeMessage(message_id, poll=poll_media)


def _request_calls(client: FakeClient) -> list[dict]:
    return [call for call in client.calls if call["method"] == "request"]


@pytest.mark.asyncio
async def test_vote_poll_sends_poll_answer_bytes(monkeypatch):
    request_cls = _install_fake_telethon(monkeypatch)
    client = FakeClient()
    client.messages = [_poll_message(5, [b"opt-0", b"opt-1", b"opt-2"])]
    runner = _runner(client)

    result = await runner.vote_poll(5, [0, 2])

    assert result == {"message_id": 5, "options": [0, 2], "voted": True}
    request = _request_calls(client)[-1]["args"][0]
    assert isinstance(request, request_cls)
    assert request.msg_id == 5
    assert request.options == [b"opt-0", b"opt-2"]
    assert all(isinstance(option, bytes) for option in request.options)
    # The real request serializes ``Vector<bytes>``; this would raise if an
    # int index had leaked into ``options``.
    assert request._bytes().startswith(b"vote")


@pytest.mark.asyncio
async def test_vote_poll_encodes_str_option_text(monkeypatch):
    _install_fake_telethon(monkeypatch)
    client = FakeClient()
    client.messages = [_poll_message(6, ["РґР°", "РЅРµС‚"])]
    runner = _runner(client)

    await runner.vote_poll(6, [1])

    request = _request_calls(client)[-1]["args"][0]
    assert request.options == ["РЅРµС‚".encode("utf-8")]


@pytest.mark.asyncio
async def test_vote_poll_rejects_non_bytes_and_out_of_range_before_request(
    monkeypatch,
):
    _install_fake_telethon(monkeypatch)
    client = FakeClient()
    runner = _runner(client)

    client.messages = [_poll_message(7, [123, 456])]
    with pytest.raises(ScenarioError):
        await runner.vote_poll(7, [0])
    assert _request_calls(client) == []

    client.messages = [_poll_message(8, [b"a", b"b"])]
    with pytest.raises(ScenarioError):
        await runner.vote_poll(8, [2])
    assert _request_calls(client) == []

    client.messages = [FakeMessage(9, text="not a poll")]
    with pytest.raises(ScenarioError):
        await runner.vote_poll(9, [0])
    assert _request_calls(client) == []


@pytest.mark.asyncio
async def test_vote_poll_validates_input_indexes(monkeypatch):
    _install_fake_telethon(monkeypatch)
    client = FakeClient()
    client.messages = [_poll_message(5, [b"a", b"b"])]
    runner = _runner(client)

    with pytest.raises(ValueError):
        await runner.vote_poll(5, [])
    with pytest.raises(ValueError):
        await runner.vote_poll(5, [0, 0])
    with pytest.raises(ValueError):
        await runner.vote_poll(5, [-1])
    assert _request_calls(client) == []


def test_real_telethon_send_vote_request_enforces_bytes_contract():
    """Independent confirmation against a real Telethon install, when present."""
    telethon = pytest.importorskip("telethon")
    from telethon.tl.types import InputPeerEmpty

    request_cls = telethon.tl.functions.messages.SendVoteRequest
    good = request_cls(
        peer=InputPeerEmpty(), msg_id=5, options=[b"opt-0", b"opt-2"]
    )
    assert good._bytes()
    with pytest.raises(TypeError):
        request_cls(
            peer=InputPeerEmpty(), msg_id=5, options=[0, 2]
        )._bytes()


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.mark.asyncio
async def test_wait_for_message_returns_match_and_times_out():
    clock = FakeClock()
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock.advance(seconds)

    client = FakeClient()
    runner = _runner(client, clock=clock, sleep=sleep)
    calls = {"n": 0}

    def handler(kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            return []
        return [FakeMessage(10, text="the answer", sender_id=111)]

    client.get_messages_handler = handler
    record = await runner.wait_for_message(query="answer", timeout=10)
    assert record.message_id == 10
    assert record.text == "the answer"
    assert sleeps == [1.0, 1.0]

    client.get_messages_handler = lambda kwargs: []
    with pytest.raises(WaitTimeout):
        await runner.wait_for_message(query="never", timeout=2)


@pytest.mark.asyncio
async def test_wait_for_message_predicate_since_id_and_self_filter():
    clock = FakeClock()
    client = FakeClient()
    runner = _runner(client, clock=clock, sleep=lambda seconds: asyncio.sleep(0))
    client.get_messages_handler = lambda kwargs: [
        FakeMessage(10, text="new", sender_id=999),
        FakeMessage(5, text="old", sender_id=999),
    ]
    record = await runner.wait_for_message(
        predicate=lambda item: item.message_id == 10,
        since_id=7,
        from_self=True,
        timeout=1,
    )
    assert record.message_id == 10


@pytest.mark.asyncio
async def test_delete_own_messages_refuses_foreign_messages():
    client = FakeClient()
    own = FakeMessage(1, sender_id=999)
    foreign = FakeMessage(2, sender_id=111)
    client.messages = [own, foreign]
    runner = _runner(client)

    with pytest.raises(ScenarioError):
        await runner.delete_own_messages([1, 2])
    assert not [c for c in client.calls if c["method"] == "delete_messages"]

    client.messages = [own]
    deleted = await runner.delete_own_messages([1])
    assert deleted == [1]
    call = [c for c in client.calls if c["method"] == "delete_messages"][-1]
    assert call["args"] == (TEST_CHAT_ID, [1])
    assert call["kwargs"]["revoke"] is True


@pytest.mark.asyncio
async def test_flood_wait_retry_is_bounded():
    attempts: list[int] = []
    sleeps: list[float] = []

    async def operation():
        attempts.append(1)
        if len(attempts) < 3:
            raise FloodWaitError(0)
        return "ok"

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    assert await retry_flood_wait(
        operation, max_retries=2, sleep=sleep
    ) == "ok"
    assert len(attempts) == 3
    assert sleeps == [0, 0]


@pytest.mark.asyncio
async def test_flood_wait_exceeded_on_retry_bound_and_long_wait():
    attempts: list[int] = []
    retry_sleeps: list[float] = []

    async def always_flood():
        attempts.append(1)
        raise FloodWaitError(1)

    async def retry_sleep(seconds: float) -> None:
        retry_sleeps.append(seconds)

    with pytest.raises(FloodWaitExceeded):
        await retry_flood_wait(always_flood, max_retries=1, sleep=retry_sleep)
    assert len(attempts) == 2
    assert retry_sleeps == [1.0]

    long_attempts: list[int] = []

    async def long_flood():
        long_attempts.append(1)
        raise FloodWaitError(120)

    async def no_sleep(seconds: float) -> None:
        raise AssertionError("must not sleep past the max wait")

    with pytest.raises(FloodWaitExceeded):
        await retry_flood_wait(
            long_flood, max_retries=5, max_wait_seconds=60, sleep=no_sleep
        )
    assert len(long_attempts) == 1


@pytest.mark.asyncio
async def test_session_revoked_surfaces_as_typed_error():
    async def revoked():
        raise AuthKeyUnregisteredError()

    with pytest.raises(SessionRevoked):
        await retry_flood_wait(revoked)

    client = FakeClient()
    client.send_message_error = AuthKeyUnregisteredError()
    runner = _runner(client)
    with pytest.raises(SessionRevoked):
        await runner.send_text("hello")


def test_telethon_missing_error_is_actionable(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "telethon":
            raise ImportError("no telethon")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(TelethonUnavailable) as info:
        client_mod._import_telethon()
    assert "requirements.txt" in str(info.value)


def test_build_client_uses_session_and_env_credentials(monkeypatch, tmp_path):
    fake = types.ModuleType("telethon")

    class FakeTelegramClient:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    fake.TelegramClient = FakeTelegramClient
    monkeypatch.setitem(sys.modules, "telethon", fake)
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash-value")
    session = tmp_path / "lightnight"

    built = build_client(session)

    assert built.args[0] == str(session.resolve())
    assert built.args[1:] == (12345, "hash-value")
    assert "hash-value" not in repr(built.kwargs)


@pytest.mark.asyncio
async def test_connect_client_checks_authorization_and_revocation(
    monkeypatch, tmp_path
):
    fake = types.ModuleType("telethon")
    state = {"authorized": True, "revoked": None, "instances": []}

    class FakeTelegramClient:
        def __init__(self, *args, **kwargs):
            self.connected = False
            self.disconnected = False
            state["instances"].append(self)

        async def connect(self):
            self.connected = True

        async def disconnect(self):
            self.disconnected = True

        async def is_user_authorized(self):
            if state["revoked"] is not None:
                raise state["revoked"]
            return state["authorized"]

    fake.TelegramClient = FakeTelegramClient
    monkeypatch.setitem(sys.modules, "telethon", fake)
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash-value")
    monkeypatch.setenv("ADMINBOT_TELEGRAM_SESSION", str(tmp_path / "session"))

    connected = await connect_client()
    assert connected.connected is True
    assert connected.disconnected is False

    state["authorized"] = False
    with pytest.raises(NotAuthorized):
        await connect_client()
    assert state["instances"][-1].disconnected is True

    state["authorized"] = True
    state["revoked"] = AuthKeyUnregisteredError()
    with pytest.raises(SessionRevoked):
        await connect_client()
    assert state["instances"][-1].disconnected is True


def test_session_path_must_stay_outside_repo(monkeypatch, tmp_path):
    monkeypatch.setenv("ADMINBOT_TELEGRAM_SESSION", str(tmp_path / "s"))
    assert resolve_session_path() == (tmp_path / "s").resolve()

    monkeypatch.setenv(
        "ADMINBOT_TELEGRAM_SESSION", str(repo_root() / "bad.session")
    )
    with pytest.raises(SafetyError):
        resolve_session_path()


def test_message_record_repr_and_dict_hide_raw_payload():
    raw = FakeMessage(1, text="PRIVATE PAYLOAD")
    record = MessageRecord(
        message_id=1,
        date=None,
        media_kind="text",
        text=None,
        sender_id=999,
        chat_id=TEST_CHAT_ID,
        raw=raw,
    )
    assert "PRIVATE PAYLOAD" not in repr(record)
    assert "raw" not in record.as_dict()
    assert "text" in record.as_dict()


@pytest.mark.asyncio
async def test_scenario_composes_generate_reply_edit():
    client = FakeClient()
    runner = _runner(client)
    spec = {
        "name": "generate-reply-edit",
        "steps": [
            {
                "name": "send",
                "action": "send_text",
                "args": {"text": "generate"},
                "save_as": "sent",
            },
            {
                "name": "reply",
                "action": "reply_to",
                "args": {"message_id": "$sent.message_id", "text": "reply"},
            },
            {
                "name": "edit",
                "action": "edit_message",
                "args": {"message_id": "$sent.message_id", "text": "edited"},
            },
        ],
    }

    result = await run_scenario_spec(runner, spec)

    assert result.ok is True
    assert [step.name for step in result.steps] == ["send", "reply", "edit"]
    assert [call["method"] for call in client.calls] == [
        "send_message", "send_message", "edit_message",
    ]
    sent_id = client.calls[0]["result"].id
    assert client.calls[1]["kwargs"]["reply_to"] == sent_id
    assert client.calls[2]["args"] == (TEST_CHAT_ID, sent_id, "edited")


@pytest.mark.asyncio
async def test_scenario_rejects_unknown_action_and_stops_on_error():
    with pytest.raises(ScenarioError):
        Scenario.from_spec({"steps": [{"action": "rm_rf"}]})
    with pytest.raises(ScenarioError):
        Scenario.from_spec({"steps": []})

    client = FakeClient()
    runner = _runner(client)
    spec = {
        "steps": [
            {"name": "bad", "action": "send_text", "args": {"text": ""}},
            {"name": "never", "action": "send_text", "args": {"text": "x"}},
        ]
    }
    result = await run_scenario_spec(runner, spec)
    assert result.ok is False
    assert [step.name for step in result.steps] == ["bad"]
    assert client.calls == []


def test_cli_dry_run_validates_without_connecting_or_leaking(monkeypatch, capsys, tmp_path):
    import tools.telegram_e2e.__main__ as cli

    monkeypatch.setenv("TELEGRAM_API_HASH", "super-secret-hash")
    monkeypatch.setenv("ADMINBOT_TELEGRAM_SESSION", str(tmp_path / "session"))

    def boom(*args, **kwargs):
        raise AssertionError("dry-run must not connect")

    monkeypatch.setattr(cli, "connect_client", boom)
    rc = cli.main(["--dry-run", "send", "--text", "hello"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "hello" in out
    assert "super-secret-hash" not in out + err
    assert str(tmp_path) not in out + err

    rc = cli.main(["--dry-run", "--chat-id", "123", "send", "--text", "x"])
    out, err = capsys.readouterr()
    assert rc == 2
    assert "SafetyError" in err


async def _async_noop(*args, **kwargs):
    return None


def _fake_connect(client: FakeClient):
    async def connect_client(*args, **kwargs):
        return client

    return connect_client


def test_cli_scenario_result_is_redacted(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    client = FakeClient()
    monkeypatch.setenv("TELEGRAM_API_HASH", "scenario-secret-hash")
    monkeypatch.setenv("TELEGRAM_API_ID", "9876543210")
    monkeypatch.setattr(cli, "connect_client", _fake_connect(client))
    monkeypatch.setattr(cli, "safe_disconnect", _async_noop)
    spec = json.dumps({
        "name": "redact",
        "steps": [
            {
                "name": "echo",
                "action": "send_text",
                "args": {"text": "scenario-secret-hash 9876543210"},
            }
        ],
    })

    rc = cli.main(["--transport", "telethon", "scenario", "--json", spec])
    out, err = capsys.readouterr()

    assert rc == 0
    assert "scenario-secret-hash" not in out + err
    assert "9876543210" not in out + err
    assert "<redacted>" in out


def test_cli_scenario_failure_returns_nonzero(monkeypatch, capsys):
    import tools.telegram_e2e.__main__ as cli

    client = FakeClient()
    monkeypatch.setattr(cli, "connect_client", _fake_connect(client))
    monkeypatch.setattr(cli, "safe_disconnect", _async_noop)
    spec = json.dumps({
        "name": "fails",
        "steps": [
            {"name": "bad", "action": "send_text", "args": {"text": ""}}
        ],
    })

    rc = cli.main(["--transport", "telethon", "scenario", "--json", spec])
    out, err = capsys.readouterr()

    assert rc != 0
    assert '"ok": false' in out
    assert "ValueError" in out


def test_redact_hides_api_and_proxy_credentials(monkeypatch, tmp_path):
    import tools.telegram_e2e.__main__ as cli

    monkeypatch.setenv("TELEGRAM_API_HASH", "hash-secret")
    monkeypatch.setenv("TELEGRAM_API_ID", "4242424242")
    monkeypatch.setenv(
        "ADMINBOT_TELEGRAM_PROXY",
        "socks5://proxyuser:proxypass@host:1080",
    )
    monkeypatch.setenv("ADMINBOT_TELEGRAM_SESSION", str(tmp_path / "session"))

    text = (
        "hash-secret 4242424242 socks5://proxyuser:proxypass@host:1080 "
        "proxyuser proxypass"
    )
    redacted = cli._redact(text)

    for secret in (
        "hash-secret",
        "4242424242",
        "proxypass",
        "proxyuser",
    ):
        assert secret not in redacted
    assert "<redacted>" in redacted


def _make_sqlite_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE mca_bot_outputs ("
        "output_id INTEGER PRIMARY KEY, bot_user_id INTEGER, chat_id INTEGER, "
        "tg_message_id INTEGER, revision_no INTEGER, sent_at INTEGER, "
        "parent_message_ref TEXT, output_kind TEXT, content_text TEXT, "
        "content_ref TEXT, content_hash TEXT, correlation_id TEXT, "
        "source_feature TEXT, delivery_status TEXT, created_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE mca_media_assets ("
        "asset_id TEXT PRIMARY KEY, message_key TEXT, chat_id INTEGER, "
        "tg_message_id INTEGER, asset_kind TEXT, file_id TEXT, "
        "file_unique_id TEXT, size_variant TEXT, content_hash TEXT, mime TEXT, "
        "byte_size INTEGER, width INTEGER, height INTEGER, media_group_id TEXT, "
        "revision INTEGER, created_at INTEGER, updated_at INTEGER)"
    )
    conn.execute(
        "INSERT INTO mca_bot_outputs VALUES "
        "(1, 42, ?, 10, 1, 100, NULL, 'direct_reply', 'private text', NULL, "
        "'hash1', 'corr-1', 'direct', 'delivered', 100)",
        (TEST_CHAT_ID,),
    )
    conn.execute(
        "INSERT INTO mca_media_assets VALUES "
        "('asset-1', 'key', ?, 10, 'photo', 'file-id', 'unique-id', 'original', "
        "'hash1', 'image/jpeg', 123, 10, 20, 'group-1', 1, 100, 100)",
        (TEST_CHAT_ID,),
    )
    conn.commit()
    conn.close()


def test_adminbot_checks_read_compact_records_without_message_text(tmp_path):
    db = tmp_path / "adminbot.db"
    _make_sqlite_db(db)

    outputs = read_bot_outputs(db_path=db, chat_id=TEST_CHAT_ID)
    assert len(outputs) == 1
    assert outputs[0]["tg_message_id"] == 10
    assert outputs[0]["output_kind"] == "direct_reply"
    assert "content_text" not in outputs[0]

    filtered = read_bot_outputs(
        db_path=db, chat_id=TEST_CHAT_ID, correlation_id="corr-1"
    )
    assert len(filtered) == 1

    assets = read_media_assets(db_path=db, chat_id=TEST_CHAT_ID)
    assert len(assets) == 1
    assert assets[0]["asset_kind"] == "photo"
    assert "file_id" not in assets[0]


def test_adminbot_checks_missing_table_is_empty_not_fatal(tmp_path):
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    assert read_bot_outputs(db_path=db) == []
    assert read_media_assets(db_path=db) == []


@pytest.mark.asyncio
async def test_worker_budget_requires_dsn_and_is_read_only_sql():
    sql, params = worker_budget_sql(
        day="2026-12-02", scope="global", metric="llm_calls", limit=5
    )
    assert sql.startswith("SELECT day, scope, metric, used, updated_at")
    assert "INSERT" not in sql.upper()
    assert " UPDATE " not in f" {sql.upper()} "
    assert " DELETE " not in f" {sql.upper()} "
    assert params[-1] == 5

    with pytest.raises(ChecksUnavailable):
        await read_worker_budget(dsn="")
