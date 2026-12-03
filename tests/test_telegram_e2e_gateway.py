"""Contract tests for the Telegram E2E gateway.

No network and no Telethon/Playwright installation: the service is exercised
against a fake client and fake browser opener.  Live authentication is never
required or faked.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.telegram_e2e import gateway as gateway_mod
from tools.telegram_e2e.errors import (
    BrowserUnavailable,
    GatewayBusy,
    NotAuthorized,
    SafetyError,
    SessionRevoked,
)
from tools.telegram_e2e.gateway import (
    GatewayConfig,
    GatewayService,
    ProcessLock,
    ScenarioLock,
    map_error,
)
from tools.telegram_e2e.protocol import (
    BAD_REQUEST,
    BUSY,
    NETWORK_UNAVAILABLE,
    NOT_AUTHORIZED,
    SAFETY_ERROR,
    SESSION_REVOKED,
    Request,
    decode_request_line,
    decode_response,
    encode_request,
    parse_request,
)
from tools.telegram_e2e.runner import TelegramRunner
from tools.telegram_e2e.safety import TEST_CHAT_ID, TEST_CHAT_RAW_PEER_ID


class FakeUser:
    def __init__(self, user_id: int = 999, username: str = "lightnight"):
        self.id = user_id
        self.username = username
        self.first_name = "Light"
        self.last_name = "Night"


class FakeMessage:
    def __init__(
        self,
        message_id: int,
        *,
        text: str | None = None,
        sender_id: int = 999,
        chat_id: int = TEST_CHAT_ID,
        media: str | None = None,
        poll=None,
        buttons=None,
    ):
        self.id = message_id
        self.message = text
        self.text = text
        self.date = datetime(2026, 12, 4, tzinfo=timezone.utc)
        self.sender_id = sender_id
        self.chat_id = chat_id
        self.photo = "photo" if media == "photo" else None
        self.video = "video" if media == "video" else None
        self.voice = "voice" if media == "voice" else None
        self.document = "document" if media == "document" else None
        self.poll = poll
        self.buttons = buttons
        self.click_calls: list[int] = []

    async def click(self, i=None, j=None, **kwargs):
        self.click_calls.append(i)
        return FakeMessage(self.id + 1000, text="clicked")


class FakeClient:
    def __init__(self):
        self.calls: list[dict] = []
        self.me = FakeUser()
        self.messages: list[FakeMessage] = []
        self.next_id = 100
        self.send_errors: list[BaseException | None] = []
        self.click_error: BaseException | None = None
        self.max_active = 0
        self.active = 0
        self.send_delay = 0.0
        self.insert_before_error = True
        self.permissions = SimpleNamespace(
            is_admin=True, is_creator=False, is_banned=False
        )

    def _record(self, method: str, *args, **kwargs) -> dict:
        call = {"method": method, "args": args, "kwargs": kwargs}
        self.calls.append(call)
        return call

    def _insert(self, *, text=None, media=None) -> FakeMessage:
        message = FakeMessage(self.next_id, text=text, media=media)
        self.next_id += 1
        self.messages.insert(0, message)
        return message

    async def send_message(self, entity, text, **kwargs):
        self._record("send_message", entity, text, **kwargs)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.send_delay:
                await asyncio.sleep(self.send_delay)
            error = self.send_errors.pop(0) if self.send_errors else None
            if error is not None and not self.insert_before_error:
                raise error
            message = self._insert(text=text)
            if error is not None:
                raise error
            return message
        finally:
            self.active -= 1

    async def send_file(self, entity, file, **kwargs):
        self._record("send_file", entity, file, **kwargs)
        if isinstance(file, list):
            return [self._insert(media="document") for _ in file]
        return self._insert(media="photo")

    async def get_messages(self, entity, **kwargs):
        self._record("get_messages", entity, **kwargs)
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

    async def delete_messages(self, entity, ids, **kwargs):
        self._record("delete_messages", entity, ids, **kwargs)
        return True

    async def get_permissions(self, entity, user_id):
        self._record("get_permissions", entity, user_id)
        return self.permissions

    async def __call__(self, request):
        self._record("request", request)
        return True


class ButtonStub:
    def __init__(self, text: str):
        self.text = text


def _install_fake_telethon(monkeypatch):
    class SendVoteRequest:
        def __init__(self, *, peer, msg_id, options):
            self.peer = peer
            self.msg_id = msg_id
            self.options = options

    telethon = types.ModuleType("telethon")
    tl = types.ModuleType("telethon.tl")
    functions = types.ModuleType("telethon.tl.functions")
    messages = types.ModuleType("telethon.tl.functions.messages")
    messages.SendVoteRequest = SendVoteRequest
    telethon.tl = tl
    tl.functions = functions
    functions.messages = messages
    monkeypatch.setitem(sys.modules, "telethon", telethon)
    return SendVoteRequest


class FakeChecks:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def bot_outputs(self, **kwargs):
        self.calls.append(("bot_outputs", kwargs))
        return [{"tg_message_id": 10, "output_kind": "direct_reply"}]

    def media_assets(self, **kwargs):
        self.calls.append(("media_assets", kwargs))
        return [{"tg_message_id": 10, "asset_kind": "photo"}]


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


async def _no_sleep(_seconds: float) -> None:
    return None


def _config(tmp_path: Path) -> GatewayConfig:
    data = tmp_path / "gateway-data"
    return GatewayConfig(
        data_dir=data,
        uploads_dir=data / "uploads",
        screenshots_dir=data / "screenshots",
        lock_path=data / "gateway.lock",
        socket_path=None,
        tcp_host="127.0.0.1",
        tcp_port=0,
    )


def _service(
    tmp_path: Path,
    client: FakeClient,
    *,
    checks=None,
    opener=None,
    **kwargs,
) -> GatewayService:
    runner_holder = {"runner": None}

    async def default_opener():
        if runner_holder["runner"] is None:
            runner_holder["runner"] = TelegramRunner(client, TEST_CHAT_ID)
        return runner_holder["runner"]

    return GatewayService(
        _config(tmp_path),
        telethon_opener=opener or default_opener,
        checks=checks or FakeChecks(),
        sleep=kwargs.pop("sleep", _no_sleep),
        clock=kwargs.pop("clock", FakeClock()),
        require_session_file=False,
        **kwargs,
    )


async def _call(
    service: GatewayService,
    op: str,
    args: dict | None = None,
    *,
    owner: str | None = None,
    scenario_token: str | None = None,
    wait_seconds: float = 0.0,
):
    request = parse_request(
        {
            "op": op,
            "args": args or {},
            "owner": owner,
            "scenario_token": scenario_token,
            "wait_seconds": wait_seconds,
        }
    )
    return await service.dispatch_async(request)


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


def test_protocol_rejects_unknown_op_and_oversize_line():
    with pytest.raises(Exception):
        parse_request({"op": "run_python", "args": {}})
    with pytest.raises(Exception):
        parse_request({"op": "status", "args": {}, "protocol": 99})
    with pytest.raises(Exception):
        decode_request_line(b"x" * (2 * 1024 * 1024 + 1))


def test_protocol_rejects_chat_targets_and_bad_send_args():
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {"kind": "text", "text": "x",
                                              "chat_id": TEST_CHAT_ID}})
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {
            "kind": "text", "text": "x",
            "chat_id": TEST_CHAT_RAW_PEER_ID}})
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {"kind": "text", "text": ""}})
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {
            "kind": "text", "text": "x" * 5000}})
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {
            "kind": "album", "paths": ["a.jpg"]}})
    with pytest.raises(Exception):
        parse_request({"op": "send", "args": {
            "kind": "text", "text": "x", "reply_to": 0}})


def test_protocol_request_roundtrip_keeps_envelope():
    request = parse_request({
        "op": "wait",
        "args": {"query": "ok", "timeout": 5},
        "owner": "builder",
        "request_id": "r1",
    })
    decoded = decode_request_line(encode_request(request))
    assert decoded.op == "wait"
    assert decoded.args["timeout"] == 5
    assert decoded.owner == "builder"
    assert decoded.request_id == "r1"


# ---------------------------------------------------------------------------
# Dispatch primitives
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gateway_send_and_reply(tmp_path):
    client = FakeClient()
    service = _service(tmp_path, client)

    sent = await _call(service, "send", {"kind": "text", "text": "hello"})
    assert sent.ok is True
    assert sent.result["text"] == "hello"
    assert sent.result["message_id"] == 100

    replied = await _call(
        service, "reply", {"kind": "text", "message_id": 100, "text": "back"}
    )
    assert replied.ok is True
    assert client.calls[-1]["kwargs"]["reply_to"] == 100


@pytest.mark.asyncio
async def test_gateway_click_and_vote(tmp_path, monkeypatch):
    request_cls = _install_fake_telethon(monkeypatch)
    client = FakeClient()
    buttons = [[ButtonStub("one"), ButtonStub("two")], [ButtonStub("three")]]
    poll_message = FakeMessage(
        7,
        poll=SimpleNamespace(
            poll=SimpleNamespace(
                answers=[SimpleNamespace(option=b"yes"), SimpleNamespace(option=b"no")]
            )
        ),
    )
    client.messages = [
        FakeMessage(5, buttons=buttons),
        poll_message,
    ]
    service = _service(tmp_path, client)

    clicked = await _call(service, "click", {"message_id": 5, "button_index": 1})
    assert clicked.ok is True
    assert clicked.result["clicked"] is True
    assert client.messages[0].click_calls == [1]

    voted = await _call(service, "vote", {"message_id": 7, "options": [1]})
    assert voted.ok is True
    assert voted.result["voted"] is True
    request = client.calls[-1]["args"][0]
    assert isinstance(request, request_cls)
    assert request.options == [b"no"]


@pytest.mark.asyncio
async def test_gateway_read_models_and_delivery(tmp_path):
    client = FakeClient()
    client.messages = [FakeMessage(10, text="answer", sender_id=42)]
    checks = FakeChecks()
    service = _service(tmp_path, client, checks=checks)

    messages = await _call(service, "messages", {"limit": 5})
    assert messages.ok is True
    assert messages.result[0]["message_id"] == 10

    delivery = await _call(service, "delivery", {"message_id": 10})
    assert delivery.ok is True
    assert delivery.result["bot_outputs"][0]["tg_message_id"] == 10
    assert checks.calls[0][0] == "bot_outputs"

    member = await _call(service, "member_state", {"user_id": 321})
    assert member.ok is True
    assert member.result["status"] == "SimpleNamespace"
    assert member.result["is_admin"] is True


# ---------------------------------------------------------------------------
# Error taxonomy
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gateway_maps_auth_and_revocation(tmp_path):
    async def unauthorized():
        raise NotAuthorized("not authorized")

    service = _service(tmp_path, FakeClient(), opener=unauthorized)
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.ok is False
    assert response.error["code"] == NOT_AUTHORIZED

    async def revoked():
        raise SessionRevoked("revoked")

    service = _service(tmp_path, FakeClient(), opener=revoked)
    response = await _call(service, "send", {"kind": "text", "text": "x"})
    assert response.ok is False
    assert response.error["code"] == SESSION_REVOKED


def test_gateway_safety_error_maps_to_safety_code():
    code, _, retryable, _ = map_error(SafetyError("foreign chat"), "send")
    assert code == SAFETY_ERROR
    assert retryable is False


# ---------------------------------------------------------------------------
# Reconnect, duplicate avoidance and non-idempotent actions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gateway_retries_transient_send_without_duplicate(tmp_path):
    client = FakeClient()
    client.send_errors = [OSError("transient")]
    service = _service(tmp_path, client)

    response = await _call(service, "send", {"kind": "text", "text": "hello"})

    assert response.ok is True
    # The first attempt reached the fake server and inserted the message; the
    # verify callback returned it instead of sending a second copy.
    send_calls = [c for c in client.calls if c["method"] == "send_message"]
    assert len(send_calls) == 1
    assert response.result["message_id"] == 100


@pytest.mark.asyncio
async def test_gateway_bounded_retry_then_network_error(tmp_path):
    client = FakeClient()
    client.insert_before_error = False
    client.send_errors = [OSError("down"), OSError("down"), OSError("down")]
    service = _service(tmp_path, client)

    response = await _call(service, "send", {"kind": "text", "text": "hello"})

    assert response.ok is False
    assert response.error["code"] == NETWORK_UNAVAILABLE
    assert response.error["details"]["may_have_succeeded"] is True
    assert len(
        [c for c in client.calls if c["method"] == "send_message"]
    ) == 3


@pytest.mark.asyncio
async def test_gateway_does_not_retry_click(tmp_path):
    client = FakeClient()
    message = FakeMessage(5, buttons=[[ButtonStub("one")]])

    async def broken_click(i=None, j=None, **kwargs):
        raise OSError("dropped")

    message.click = broken_click
    client.messages = [message]
    service = _service(tmp_path, client)

    response = await _call(service, "click", {"message_id": 5, "button_index": 0})

    assert response.ok is False
    assert response.error["code"] == NETWORK_UNAVAILABLE
    assert response.error["retryable"] is False
    assert response.error["details"]["may_have_succeeded"] is True
    assert service._runner is None


# ---------------------------------------------------------------------------
# Serialization and scenario lock
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scenario_acquires_and_releases_ephemeral_lock(tmp_path):
    client = FakeClient()
    service = _service(tmp_path, client)
    spec = {
        "name": "scenario",
        "steps": [{"action": "send_text", "args": {"text": "hi"}}],
    }

    response = await _call(service, "scenario", {"spec": spec})

    assert response.ok is True
    assert response.result["ok"] is True
    assert service._scenario.held is False


@pytest.mark.asyncio
async def test_gateway_server_framing_roundtrip(tmp_path):
    client = FakeClient()
    service = _service(tmp_path, client)
    config = _config(tmp_path)

    async def handler(reader, writer):
        await gateway_mod._handle_client(service, config, reader, writer)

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
        line = await asyncio.wait_for(reader.readline(), 5)
        response = decode_response(line)
        assert response.ok is True
        assert response.result["text"] == "wire"

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"{not json}\n")
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), 5)
        broken = decode_response(line)
        assert broken.ok is False
        assert broken.error["code"] == BAD_REQUEST
    finally:
        if writer is not None:
            writer.close()
            await writer.wait_closed()
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_gateway_serializes_operations(tmp_path):
    client = FakeClient()
    client.send_delay = 0.05
    service = _service(tmp_path, client)

    first = asyncio.create_task(
        _call(service, "send", {"kind": "text", "text": "one"})
    )
    second = asyncio.create_task(
        _call(service, "send", {"kind": "text", "text": "two"})
    )
    responses = await asyncio.gather(first, second)

    assert all(response.ok for response in responses)
    assert client.max_active == 1


@pytest.mark.asyncio
async def test_scenario_lock_blocks_other_owner_but_not_reads(tmp_path):
    client = FakeClient()
    service = _service(tmp_path, client)

    acquired = await _call(service, "lock_acquire", {"owner": "a", "ttl": 60})
    assert acquired.ok is True
    token = acquired.result["token"]

    blocked = await _call(
        service, "send", {"kind": "text", "text": "x"}, owner="b"
    )
    assert blocked.ok is False
    assert blocked.error["code"] == BUSY
    assert blocked.error["details"]["owner"] == "a"

    read = await _call(service, "messages", {"limit": 5}, owner="b")
    assert read.ok is True

    same_owner = await _call(
        service,
        "send",
        {"kind": "text", "text": "owned"},
        owner="a",
        scenario_token=token,
    )
    assert same_owner.ok is True

    released = await _call(service, "lock_release", {"token": token})
    assert released.ok is True

    after = await _call(service, "send", {"kind": "text", "text": "free"}, owner="b")
    assert after.ok is True


def test_scenario_lock_ttl_expires():
    clock = FakeClock()
    lock = ScenarioLock(clock=clock)
    token = lock.acquire("owner", ttl=10)
    assert lock.held is True
    clock.advance(11)
    assert lock.held is False
    assert lock.release(token) is False
    assert lock.status()["held"] is False


def test_process_lock_is_exclusive(tmp_path):
    first = ProcessLock(tmp_path / "gateway.lock")
    second = ProcessLock(tmp_path / "gateway.lock")
    try:
        assert first.acquire() is True
        assert second.acquire() is False
    finally:
        first.release()
    try:
        assert second.acquire() is True
    finally:
        second.release()


# ---------------------------------------------------------------------------
# Upload safety and no-secret logging
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gateway_rejects_upload_outside_uploads_dir(tmp_path):
    client = FakeClient()
    service = _service(tmp_path, client)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")

    response = await _call(
        service, "send", {"kind": "photo", "path": str(outside)}
    )

    assert response.ok is False
    assert response.error["code"] == SAFETY_ERROR
    assert client.calls == []


@pytest.mark.asyncio
async def test_gateway_does_not_log_secrets_or_paths(tmp_path, caplog, monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash-secret-value")
    client = FakeClient()
    service = _service(tmp_path, client)

    with caplog.at_level(logging.DEBUG):
        response = await _call(service, "send", {"kind": "text", "text": "hi"})

    assert response.ok is True
    assert "hash-secret-value" not in caplog.text
    rendered = json.dumps(response.as_dict())
    assert "hash-secret-value" not in rendered
    assert "session" not in rendered.lower()


@pytest.mark.asyncio
async def test_status_reports_no_secret_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMINBOT_TELEGRAM_SESSION", str(tmp_path / "session"))
    service = _service(tmp_path, FakeClient())
    response = await _call(service, "status")
    assert response.ok is True
    text = json.dumps(response.result)
    assert str(tmp_path) not in text
    assert "session_path" not in text
    assert response.result["canonical_chat"]["id"] == TEST_CHAT_ID


@pytest.mark.asyncio
async def test_diagnose_does_not_launch_a_fresh_browser(tmp_path):
    service = _service(tmp_path, FakeClient())

    async def boom():
        raise AssertionError("diagnose must not open the browser")

    service._browser_opener = boom
    response = await _call(service, "diagnose")
    assert response.ok is True
    assert response.result["browser_checked"] is False


@pytest.mark.asyncio
async def test_screenshot_without_gateway_browser_is_embedded_tab_only(tmp_path):
    service = _service(tmp_path, FakeClient())

    async def no_browser():
        raise BrowserUnavailable("Playwright is not installed")

    service._browser_opener = no_browser
    response = await _call(service, "screenshot", {"label": "x"})
    assert response.ok is False
    assert response.error["code"] == "embedded_tab_unavailable"
    assert response.error["details"]["top_level_only"] is True


# ---------------------------------------------------------------------------
# CLI and client
# ---------------------------------------------------------------------------


def test_legacy_telethon_login_entrypoints_are_removed():
    import tools.telegram_e2e.gateway as gateway
    import tools.telegram_e2e.gateway_cli as cli

    assert not hasattr(gateway, "interactive_login")
    with pytest.raises(SystemExit):
        gateway.main(["login"])
    parser = cli._build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["login"])
    with pytest.raises(SystemExit):
        parser.parse_args(["navigate"])


def test_ssh_gateway_mode_is_typed_retired():
    from tools.telegram_e2e.errors import TransportRetired
    from tools.telegram_e2e.gateway_client import GatewayClient

    with pytest.raises(TransportRetired):
        GatewayClient(mode="ssh")


def test_cli_dry_run_does_not_connect(monkeypatch, capsys):
    import tools.telegram_e2e.gateway_cli as cli
    class Boom(GatewayService):  # pragma: no cover - must not be built
        def __init__(self, *args, **kwargs):
            raise AssertionError("dry-run must not create a client")

    monkeypatch.setattr(cli, "GatewayClient", Boom)
    rc = cli.main(["--dry-run", "send", "--text", "hello"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert '"dry_run": true' in out
    assert "hello" in out
    assert err == ""


def test_cli_builds_operations():
    import tools.telegram_e2e.gateway_cli as cli

    parser = cli._build_parser()
    args = parser.parse_args(["reply", "--message-id", "5", "--text", "ok"])
    op, payload = cli.build_operation(args)
    assert op == "reply"
    assert payload == {"kind": "text", "text": "ok", "message_id": 5}

    args = parser.parse_args(["lock", "acquire", "--ttl", "60"])
    op, payload = cli.build_operation(args)
    assert op == "lock_acquire"
    assert payload == {"ttl": 60}


def test_cli_auto_sizes_timeout_for_wait_and_scenario():
    import tools.telegram_e2e.gateway_cli as cli

    parser = cli._build_parser()
    args = parser.parse_args(["wait", "--query", "x", "--seconds", "180"])
    op, payload = cli.build_operation(args)
    assert cli._effective_timeout(args, op, payload) == 210.0

    spec = {
        "steps": [
            {"action": "send_text", "args": {"text": "hi"}},
            {"action": "wait_for_message", "args": {"timeout": 240}},
        ]
    }
    args = parser.parse_args(["scenario", "--json", json.dumps(spec)])
    op, payload = cli.build_operation(args)
    assert cli._effective_timeout(args, op, payload) == 300.0


def test_ssh_settings_reads_env_and_never_describes_password(monkeypatch):
    from tools.telegram_e2e.gateway_client import load_ssh_settings

    monkeypatch.setenv("ADMINBOT_E2E_SSH_HOST", "203.0.113.10")
    monkeypatch.setenv("ADMINBOT_E2E_SSH_USER", "root")
    monkeypatch.setenv("ADMINBOT_E2E_SSH_PASSWORD", "not-printed")
    settings = load_ssh_settings()
    assert settings.host == "203.0.113.10"
    assert settings.user == "root"
    described = settings.describe()
    assert "not-printed" not in json.dumps(described)
    assert described["auth"] == "password"


def test_local_stage_upload_copies_into_uploads_dir(tmp_path, monkeypatch):
    from tools.telegram_e2e.gateway_client import GatewayClient

    uploads = tmp_path / "uploads"
    source = tmp_path / "source.png"
    source.write_bytes(b"png")
    monkeypatch.setenv("ADMINBOT_E2E_SOCKET", str(tmp_path / "gateway.sock"))
    client = GatewayClient(mode="local", local_uploads=uploads)
    staged = client.stage_upload(source)
    assert Path(staged).is_file()
    assert Path(staged).parent == uploads.resolve()


def test_deploy_file_parsing_uses_latest_vps_and_never_describes_password(
    tmp_path, monkeypatch
):
    from tools.telegram_e2e.gateway_client import load_ssh_settings

    deploy = tmp_path / "deploy_commands.txt"
    deploy.write_text(
        "ip: 198.51.100.1\n"
        "user: old\n"
        "pass: old-secret\n"
        "\n"
        "New VPS IP: 203.0.113.20\n"
        "SSH port: 2222\n"
        "SSH user: root\n"
        "SSH password (current): new-secret\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ADMINBOT_DEPLOY_COMMANDS", str(deploy))
    for name in (
        "ADMINBOT_E2E_SSH_HOST",
        "ADMINBOT_E2E_SSH_USER",
        "ADMINBOT_E2E_SSH_PORT",
        "ADMINBOT_E2E_SSH_PASSWORD",
        "DEPLOY_SSH_PASSWORD",
        "ADMINBOT_E2E_SSH_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = load_ssh_settings()
    assert settings.host == "203.0.113.20"
    assert settings.port == 2222
    assert settings.user == "root"
    assert settings.password == "new-secret"
    assert "new-secret" not in json.dumps(settings.describe())


# ---------------------------------------------------------------------------
# Reconnect guard unit tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reconnect_guard_retries_bounded_and_enters_cooldown():
    from tools.telegram_e2e.reconnect import ReconnectGuard

    clock = FakeClock()
    attempts = {"n": 0, "reconnects": 0}

    async def operation():
        attempts["n"] += 1
        raise OSError("down")

    async def reconnect():
        attempts["reconnects"] += 1

    guard = ReconnectGuard(
        reconnect,
        max_attempts=2,
        base_delay=0,
        cooldown=30,
        clock=clock,
        sleep=_no_sleep,
    )
    with pytest.raises(Exception):
        await guard.run(operation)
    assert attempts == {"n": 2, "reconnects": 1}
    assert guard.in_cooldown is True

    # A cooldown rejects a new operation without hammering the network.
    with pytest.raises(Exception):
        await guard.run(operation)
    assert attempts["n"] == 2
    clock.advance(31)
    with pytest.raises(Exception):
        await guard.run(operation)
    assert attempts["n"] == 4


@pytest.mark.asyncio
async def test_reconnect_guard_does_not_retry_non_transient():
    from tools.telegram_e2e.reconnect import ReconnectGuard

    attempts = {"n": 0}

    async def operation():
        attempts["n"] += 1
        raise NotAuthorized("nope")

    async def reconnect():
        raise AssertionError("must not reconnect for an auth error")

    guard = ReconnectGuard(reconnect, sleep=_no_sleep)
    with pytest.raises(NotAuthorized):
        await guard.run(operation)
    assert attempts["n"] == 1


@pytest.mark.asyncio
async def test_reconnect_guard_verify_returns_existing_result():
    from tools.telegram_e2e.reconnect import ReconnectGuard

    state = {"calls": 0, "reconnects": 0}

    async def operation():
        state["calls"] += 1
        raise OSError("dropped after delivery")

    async def reconnect():
        state["reconnects"] += 1

    async def verify():
        return {"message_id": 42}

    guard = ReconnectGuard(reconnect, sleep=_no_sleep)
    result = await guard.run(operation, verify=verify)
    assert result == {"message_id": 42}
    assert state == {"calls": 1, "reconnects": 1}
