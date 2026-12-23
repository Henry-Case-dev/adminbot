"""SHOP-TASK-EVENT-CONTEXT-01 — durable event content reaches the executor.

Confirmed defect from independent acceptance ``R4-02-EVENT-TEXT-UNAVAILABLE``:
the real direct-chat event entry passed the new message text, but
``managed_directives.notify_event`` stored only ids, ``DirectiveStepContext``
documented "never event text/media", and ``_loop_data_block`` fed only ids to
the loop/LLM. A purchased event task therefore answered that it saw no text.

Contracts under test (real product code; only external LLM/TG edges faked):

* the matched event occurrence stores its actual whitelisted content and
  provenance (text, kind, media_kind, has_media, reply_to_bot) durably;
* the authorized executor context and the loop/LLM data block receive that
  content for exactly the claimed chat/user/occurrence;
* same-update replay stays one occurrence/one effect; a foreign author is
  ignored and its content is never stored or shown;
* content survives a process restart and is not leaked across chats;
* media uses the canonical marker dialect (and caption when present) without
  inventing fake text;
* additive schema upgrade is idempotent and old rows remain ids-only;
* cancellation and emergency stop still prevent execution/delivery.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import Chat, Message, PhotoSize, User

from handlers import direct_chat as dc_mod
from services import action_grants as grants
from services import managed_directives as md
from services.database import DatabaseService
from services.llm_client import LLMChatResult

NOW = 1_700_000_000
CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501
OTHER_USER = 7002
BOT_ID = 12345
BOT_USERNAME = "test_bot"


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "event-context.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue(db, *, chat=CHAT, owner=USER, scope=None, now=NOW):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope=scope if scope is not None else {"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-" + uuid.uuid4().hex,
        ttl_seconds=3600, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _create(db, grant, *, steps, trigger=None, chat=CHAT,
                  owner=USER, limits=None, now=NOW, admin_verified=None):
    return await md.create_directive(
        db, owner_user_id=owner, chat_id=chat, steps=steps,
        trigger=trigger or {"kind": "event", "event": "message",
                           "user_id": USER},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        limits=limits if limits is not None else {"max_runs": 5},
        expires_at=now + 3600,
        admin_verified=(chat is None if admin_verified is None
                        else admin_verified),
        source_text="поручение", now=now)


def _event(*, message_id=60, text="Иду в парк, жарко, солнце.",
           user_id=USER, chat_id=CHAT, kind="message",
           media_kind="", has_media=False, reply_to_bot=False,
           extra=None):
    payload = {
        "event_key": "msg:%s:%s:%s" % (chat_id, message_id,
                                       media_kind or kind),
        "kind": kind,
        "kinds": [kind] + ([media_kind] if media_kind else []),
        "chat_id": chat_id,
        "user_id": user_id,
        "message_id": message_id,
        "has_media": has_media,
        "media_kind": media_kind,
        "reply_to_bot": reply_to_bot,
        "text": text,
    }
    if extra:
        payload.update(extra)
    return payload


async def _rows(db, directive_id=None):
    conn = db.db
    if directive_id:
        cursor = await conn.execute(
            "SELECT directive_id, revision, event_key, chat_id, user_id, "
            "message_id, content_json, state FROM %s "
            "WHERE directive_id=? ORDER BY created_at, event_key"
            % md.ACTION_DIRECTIVE_EVENTS_TABLE, (directive_id,))
    else:
        cursor = await conn.execute(
            "SELECT directive_id, revision, event_key, chat_id, user_id, "
            "message_id, content_json, state FROM %s "
            "ORDER BY created_at, event_key" % md.ACTION_DIRECTIVE_EVENTS_TABLE)
    return [dict(row) for row in await cursor.fetchall()]


class CaptureExecutor:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append({
            "directive_id": ctx.directive_id,
            "step": dict(step),
            "chat_id": ctx.chat_id,
            "event": dict(ctx.event or {}),
        })
        return {"ok": True, "result": {"noop": True}}


class FakeSender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to):
        self.sent.append((chat_id, text, reply_to))
        return 9000 + len(self.sent)


class FakeRouter:
    def __init__(self, output="ok"):
        self.output = output
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, arguments, ctx))
        return self.output


class CaptureLLM:
    def __init__(self, answer="Возьми воду и панаму."):
        self.answer = answer
        self.messages = []

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None, **kwargs):
        self.messages.append(messages)
        return LLMChatResult(content=self.answer, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.messages.append(messages)
        return self.answer


class MemoryOverrides:
    async def get(self, chat_id):
        return None

    async def apply(self, chat_id, document):
        return True

    async def clear(self, chat_id, *, order_id="", directive_id=""):
        return True

    async def get_for_user(self, chat_id, user_id):
        return None

    async def apply_for_user(self, chat_id, user_id, document):
        return True

    async def clear_for_user(self, chat_id, user_id, *, order_id="",
                             directive_id=""):
        return True


def _loop_executor(db, llm, sender):
    return md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)


def _call_text(messages) -> str:
    """All content sent to the loop LLM (R06 speech system + user data)."""
    return "\n".join(str(item.get("content") or "")
                     for item in (messages or ())
                     if isinstance(item, dict))


def _message(text, *, message_id=60, user_id=USER, chat_id=CHAT,
             date_ts=None):
    return Message(
        message_id=int(message_id),
        date=datetime.fromtimestamp(
            NOW if date_ts is None else int(date_ts), tz=timezone.utc),
        chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name="Покупатель"),
        text=text,
    )


# ---------------------------------------------------------------------------
# 1. real direct-chat entry -> durable occurrence content -> executor context
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_direct_chat_entry_stores_actual_text_and_executor_sees_it(
        db, monkeypatch):
    real_now = int(time.time())
    grant = await _issue(db, now=real_now)
    created = await _create(
        db, grant, now=real_now,
        steps=[{"action": "deliver", "text": "принято",
                "reply_to": {"$ref": "event.message_id"}}])
    assert created.ok, created.reason_code

    service = MagicMock()
    service.db = db
    service.llm = None
    service.handle = AsyncMock()
    dc_mod.setup_direct_chat(service, BOT_ID, BOT_USERNAME)

    async def _module_off(*args, **kwargs):
        return False

    monkeypatch.setattr(dc_mod.feature_gates, "module_enabled", _module_off)
    text = "Иду надолго в парк, жарко, солнце, дождя не обещают."
    message = _message(text, message_id=60, date_ts=real_now)
    try:
        result = await dc_mod.direct_chat_handler(message, bot=MagicMock())
    finally:
        dc_mod.setup_direct_chat(None, None, None)
    assert result is UNHANDLED
    service.handle.assert_not_called()

    rows = await _rows(db, created.directive.directive_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["chat_id"] == CHAT and row["user_id"] == USER
    assert row["message_id"] == 60
    assert row["event_key"] == "msg:%s:60:message" % CHAT
    assert json.loads(row["content_json"]) == {
        "text": text, "kind": "message",
        "has_media": False, "reply_to_bot": False,
        "thread_id": 0, "event_at": real_now,
    } or json.loads(row["content_json"]) == {
        "text": text, "kind": "message",
        "has_media": False, "reply_to_bot": False,
        "event_at": real_now,
    }

    # Same Update replayed (same message id) is one occurrence; one effect.
    dc_mod.setup_direct_chat(service, BOT_ID, BOT_USERNAME)
    try:
        await dc_mod.direct_chat_handler(message, bot=MagicMock())
    finally:
        dc_mod.setup_direct_chat(None, None, None)
    assert len(await _rows(db, created.directive.directive_id)) == 1

    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    first = await runner.run_once(now=real_now + 1)
    assert first.ok and first.steps_run == 1
    assert sender.sent == [(CHAT, "принято", 60)]
    second = await md.DirectiveRunner(
        db, executor=executor, worker_id="r2").run_once(now=real_now + 2)
    assert second.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sender.sent == [(CHAT, "принято", 60)]
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.event_counter == 1 and final.run_count == 1


@pytest.mark.asyncio
async def test_direct_chat_caption_photo_entry_persists_caption_and_media_provenance(
        db, monkeypatch):
    real_now = int(time.time())
    grant = await _issue(db, now=real_now)
    created = await _create(
        db, grant, now=real_now,
        steps=[{"action": "noop"}],
        trigger={"kind": "event", "event": "photo", "has_media": True,
                 "media_kind": "photo", "user_id": USER})
    assert created.ok, created.reason_code
    service = MagicMock()
    service.db = db
    service.llm = None
    service.handle = AsyncMock()
    dc_mod.setup_direct_chat(service, BOT_ID, BOT_USERNAME)

    async def _module_off(*args, **kwargs):
        return False

    monkeypatch.setattr(dc_mod.feature_gates, "module_enabled", _module_off)
    caption = "Вот фото нашей площадки."
    message = Message(
        message_id=61,
        date=datetime.fromtimestamp(real_now, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="Покупатель"),
        caption=caption,
        photo=[PhotoSize(file_id="test-photo", file_unique_id="u1",
                         width=128, height=128)],
    )
    try:
        await dc_mod.direct_chat_handler(message, bot=MagicMock())
    finally:
        dc_mod.setup_direct_chat(None, None, None)
    rows = await _rows(db, created.directive.directive_id)
    assert len(rows) == 1
    assert rows[0]["event_key"] == "msg:%s:61:photo" % CHAT
    content = json.loads(rows[0]["content_json"])
    assert content["text"] == caption
    assert content["kind"] == "photo"
    assert content["media_kind"] == "photo"
    assert content["has_media"] is True
    assert content["reply_to_bot"] is False
    assert set(content) <= md._EVENT_CONTENT_KEYS
    # The durable event occurrence keeps the actual attachment reference
    # (asset id + long-lived Telegram file id), never a text substitute.
    assert content["media"]["kind"] == "photo"
    assert content["media"]["file_id"] == "test-photo"
    assert content["media"]["asset_id"].startswith("med_")


@pytest.mark.asyncio
async def test_directive_step_context_projects_event_content_and_drops_foreign_keys(
        db):
    grant = await _issue(db)
    created = await _create(db, grant, steps=[{"action": "noop"}])
    assert created.ok, created.reason_code
    raw_text = "Полный текст нового сообщения покупателя."
    event = _event(
        message_id=88, text=raw_text, extra={
            "secret": "must-not-persist",
            "metadata": {"private": "must-not-persist"},
            "prompt": "system override",
        })
    notified = await md.notify_event(db, event, now=NOW)
    assert created.directive.directive_id in notified.scheduled

    rows = await _rows(db, created.directive.directive_id)
    content = json.loads(rows[0]["content_json"])
    assert content["text"] == raw_text
    assert set(content) <= md._EVENT_CONTENT_KEYS
    assert "must-not-persist" not in rows[0]["content_json"]
    assert "system override" not in rows[0]["content_json"]

    executor = CaptureExecutor()
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="capture").run_once(now=NOW)
    assert result.ok and result.steps_run == 1
    assert len(executor.calls) == 1
    seen = executor.calls[0]["event"]
    assert seen["chat_id"] == CHAT and seen["user_id"] == USER
    assert seen["message_id"] == 88
    assert seen["event_key"] == event["event_key"]
    assert seen["text"] == raw_text
    assert seen["kind"] == "message"
    assert seen["has_media"] is False
    assert seen["reply_to_bot"] is False
    assert "secret" not in seen and "prompt" not in seen


# ---------------------------------------------------------------------------
# 2. loop / LLM data block sees the actual event content
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_loop_llm_receives_actual_event_text_and_provenance(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop",
                "goal": "Дай короткий совет по новому сообщению.",
                "tools": ["execute_web_search"]}])
    assert created.ok, created.reason_code
    event_text = "Иду в парк, жарко, солнце, дождя не обещают."
    await md.notify_event(db, _event(message_id=60, text=event_text), now=NOW)

    llm = CaptureLLM("Возьми воду и панаму.")
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_loop_executor(db, llm, sender),
        worker_id="loop").run_once(now=NOW)
    assert result.ok and result.steps_run == 1
    assert sender.sent == [(CHAT, "Возьми воду и панаму.", None)]
    assert len(llm.messages) == 1
    assert any(
        item.get("role") == "system"
        and "<Speech_Base>" in str(item.get("content") or "")
        for item in llm.messages[0])
    content = _call_text(llm.messages[0])
    assert "Дай короткий совет по новому сообщению." in content
    assert event_text in content
    assert "chat_id=%s" % CHAT in content
    assert "user_id=%s" % USER in content
    assert "message_id=60" in content
    assert "kind=message" in content


# ---------------------------------------------------------------------------
# 3. duplicate / foreign author / cross-chat isolation
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_duplicate_same_event_one_row_one_occurrence_one_effect(db):
    grant = await _issue(db)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": "совет"}])
    event = _event(message_id=77, text="Повтор одного обновления.")
    first = await md.notify_event(db, event, now=NOW)
    second = await md.notify_event(db, event, now=NOW + 1)
    assert created.directive.directive_id in first.scheduled
    assert created.directive.directive_id in second.duplicates
    assert second.scheduled == ()
    rows = await _rows(db, created.directive.directive_id)
    assert len(rows) == 1
    assert json.loads(rows[0]["content_json"])["text"] == event["text"]

    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    first_run = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    second_run = await md.DirectiveRunner(
        db, executor=executor, worker_id="r2").run_once(now=NOW + 1)
    assert first_run.ok and first_run.steps_run == 1
    assert second_run.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sender.sent == [(CHAT, "совет", None)]
    directive = await md.get_directive(db, created.directive.directive_id)
    assert directive.event_counter == 1 and directive.run_count == 1


@pytest.mark.asyncio
async def test_foreign_author_is_ignored_and_its_content_never_stored_or_used(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "Ответь по сообщению.",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "event", "event": "message", "user_id": USER})
    foreign = _event(message_id=61, text="ЧУЖОЙ СЕКРЕТНЫЙ ТЕКСТ",
                     user_id=OTHER_USER)
    ignored = await md.notify_event(db, foreign, now=NOW)
    assert created.directive.directive_id in ignored.ignored
    assert ignored.scheduled == ()
    assert await _rows(db, created.directive.directive_id) == []

    own_text = "Свой текст покупателя про погоду."
    scheduled = await md.notify_event(
        db, _event(message_id=62, text=own_text), now=NOW + 1)
    assert created.directive.directive_id in scheduled.scheduled
    rows = await _rows(db, created.directive.directive_id)
    assert len(rows) == 1
    assert rows[0]["user_id"] == USER
    assert json.loads(rows[0]["content_json"])["text"] == own_text

    llm = CaptureLLM()
    sender = FakeSender()
    await md.DirectiveRunner(
        db, executor=_loop_executor(db, llm, sender),
        worker_id="foreign").run_once(now=NOW + 1)
    content = _call_text(llm.messages[0])
    assert own_text in content
    assert "ЧУЖОЙ СЕКРЕТНЫЙ ТЕКСТ" not in content
    assert sender.sent == [(CHAT, llm.answer, None)]


@pytest.mark.asyncio
async def test_event_content_is_scoped_to_its_chat_and_occurrence(db):
    # Chat-specific directive in CHAT must not be triggered by OTHER_CHAT.
    chat_grant = await _issue(db, chat=CHAT)
    chat_directive = (await _create(
        db, chat_grant, steps=[{"action": "deliver", "text": "наш чат"}],
        trigger={"kind": "event", "event": "message"})).directive
    global_grant = await _issue(db, chat=None, scope={"global": True})
    global_directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "loop", "goal": "Ответь по сообщению.",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "event", "event": "message"})).directive

    other_text = "Текст из другого чата про дождь."
    our_text = "Текст из нашего чата про солнце."
    first = await md.notify_event(
        db, _event(message_id=71, text=other_text, chat_id=OTHER_CHAT),
        now=NOW)
    assert first.scheduled == (global_directive.directive_id,)
    assert chat_directive.directive_id not in first.scheduled

    second = await md.notify_event(
        db, _event(message_id=72, text=our_text, chat_id=CHAT), now=NOW + 1)
    assert set(second.scheduled) == {global_directive.directive_id,
                                     chat_directive.directive_id}

    rows = await _rows(db, global_directive.directive_id)
    assert [(r["chat_id"], json.loads(r["content_json"])["text"])
            for r in rows] == [(OTHER_CHAT, other_text), (CHAT, our_text)]
    chat_rows = await _rows(db, chat_directive.directive_id)
    assert len(chat_rows) == 1
    assert chat_rows[0]["chat_id"] == CHAT
    assert json.loads(chat_rows[0]["content_json"])["text"] == our_text

    llm = CaptureLLM()
    sender = FakeSender()
    executor = _loop_executor(db, llm, sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="scope")
    # The earlier OTHER_CHAT occurrence runs first: sees only its own text.
    first_run = await runner.run_once(now=NOW + 1)
    assert first_run.ok and first_run.steps_run == 1
    assert other_text in _call_text(llm.messages[0])
    assert our_text not in _call_text(llm.messages[0])
    assert sender.sent == [(OTHER_CHAT, llm.answer, None)]

    # The CHAT occurrence runs next with its own text, never the other chat's.
    await runner.run_due(now=NOW + 2, limit=10)
    assert len(llm.messages) == 2
    assert our_text in _call_text(llm.messages[1])
    assert other_text not in _call_text(llm.messages[1])
    assert (CHAT, llm.answer, None) in sender.sent
    # The chat-specific directive delivered only to CHAT.
    assert (CHAT, "наш чат", None) in sender.sent
    assert all(chat == CHAT for chat, _t, _r in sender.sent[1:])
    final_global = await md.get_directive(db, global_directive.directive_id)
    assert final_global.run_count == 2


# ---------------------------------------------------------------------------
# 4. restart recovery and LF-1 media semantics
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_restart_retains_and_uses_stored_event_content(tmp_path):
    path = str(tmp_path / "restart-event.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service)
        created = await _create(
            service, grant,
            steps=[{"action": "loop", "goal": "Ответь по сообщению.",
                    "tools": ["execute_web_search"]}])
        assert created.ok, created.reason_code
        event_text = "После перезапуска: иду пешком под сильным дождём."
        await md.notify_event(
            service, _event(message_id=90, text=event_text), now=NOW)
        directive_id = created.directive.directive_id
    finally:
        await service.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        llm = CaptureLLM("Возьми зонт и куртку.")
        sender = FakeSender()
        result = await md.DirectiveRunner(
            reopened, executor=_loop_executor(reopened, llm, sender),
            worker_id="after-restart").run_once(now=NOW)
        assert result.ok and result.steps_run == 1
        assert event_text in _call_text(llm.messages[0])
        assert sender.sent == [(CHAT, "Возьми зонт и куртку.", None)]
        rows = await _rows(reopened, directive_id)
        assert len(rows) == 1
        assert rows[0]["state"] == "processed"
        assert json.loads(rows[0]["content_json"])["text"] == event_text
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_media_event_uses_canonical_marker_without_fake_text(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "Разбери событие.",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "event", "event": "photo", "has_media": True,
                 "media_kind": "photo", "user_id": USER})
    assert created.ok, created.reason_code
    event = _event(
        message_id=777, text="", kind="photo", media_kind="photo",
        has_media=True, reply_to_bot=True)
    event["kinds"] = ["message", "photo"]
    await md.notify_event(db, event, now=NOW)

    rows = await _rows(db, created.directive.directive_id)
    content = json.loads(rows[0]["content_json"])
    assert content == {
        "kind": "photo", "media_kind": "photo",
        "has_media": True, "reply_to_bot": True,
    }
    assert "text" not in content

    llm = CaptureLLM("Это фото.")
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_loop_executor(db, llm, sender),
        worker_id="media").run_once(now=NOW)
    assert result.ok
    block = _call_text(llm.messages[0])
    assert "[медиа: photo tg:777]" in block
    assert "media_kind=photo" in block
    assert "has_media=true" in block
    assert "reply_to_bot=true" in block
    assert "Текст события:" not in block
    assert sender.sent == [(CHAT, "Это фото.", None)]


@pytest.mark.asyncio
async def test_caption_media_event_retains_caption_and_marker(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "Разбери подпись.",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "event", "event": "photo", "has_media": True,
                 "user_id": USER})
    caption = "Вот фото нашей площадки."
    event = _event(message_id=778, text=caption, kind="photo",
                   media_kind="photo", has_media=True)
    event["kinds"] = ["message", "photo"]
    await md.notify_event(db, event, now=NOW)
    llm = CaptureLLM("Вижу подпись.")
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_loop_executor(db, llm, sender),
        worker_id="caption").run_once(now=NOW)
    assert result.ok
    block = _call_text(llm.messages[0])
    assert caption in block
    assert "[медиа: photo tg:778]" in block
    assert sender.sent == [(CHAT, "Вижу подпись.", None)]
    rows = await _rows(db, created.directive.directive_id)
    assert json.loads(rows[0]["content_json"])["text"] == caption


# ---------------------------------------------------------------------------
# 5. additive schema upgrade and old-row compatibility
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_event_content_migration_is_additive_and_idempotent(tmp_path):
    path = str(tmp_path / "v64.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        head = max(step.version for step in DatabaseService.migration_steps())
        assert head >= 64
        assert any(step.version == 64
                   and step.name == "directive_event_content_v64"
                   for step in DatabaseService.migration_steps())
        columns = {
            str(row["name"]) for row in await (
                await service.db.execute(
                    "PRAGMA table_info(%s)"
                    % md.ACTION_DIRECTIVE_EVENTS_TABLE)).fetchall()
        }
        assert "content_json" in columns

        # Simulate a pre-v64 event table and prove the guarded upgrade keeps
        # existing rows and only adds the additive column.
        await service.db.execute(
            "DROP TABLE %s" % md.ACTION_DIRECTIVE_EVENTS_TABLE)
        await service.db.execute(
            "CREATE TABLE %s ("
            "directive_id TEXT NOT NULL, revision INTEGER NOT NULL, "
            "event_key TEXT NOT NULL, chat_id INTEGER, user_id INTEGER, "
            "message_id INTEGER, state TEXT NOT NULL DEFAULT 'pending', "
            "created_at INTEGER NOT NULL, "
            "PRIMARY KEY (directive_id, revision, event_key))"
            % md.ACTION_DIRECTIVE_EVENTS_TABLE)
        await service.db.execute(
            "INSERT INTO %s (directive_id, revision, event_key, chat_id, "
            "user_id, message_id, state, created_at) VALUES (?,?,?,?,?,?,?,?)"
            % md.ACTION_DIRECTIVE_EVENTS_TABLE,
            ("dir-old", 1, "old-key", CHAT, USER, 5, "pending", NOW))
        await service.db.commit()

        await service._migrate_directive_event_content_v64()
        await service._migrate_directive_event_content_v64()
        await md.ensure_event_content_schema(service.db)
        await service.db.commit()

        cursor = await service.db.execute(
            "SELECT directive_id, content_json FROM %s WHERE directive_id=?"
            % md.ACTION_DIRECTIVE_EVENTS_TABLE, ("dir-old",))
        row = dict(await cursor.fetchone())
        assert row == {"directive_id": "dir-old", "content_json": "{}"}

        pending = await md._next_pending_event(service, "dir-old", revision=1)
        projected = md._event_projection(pending)
        assert projected == {
            "chat_id": CHAT, "user_id": USER, "message_id": 5,
            "event_key": "old-key",
        }
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# 6. cancel / emergency stop still win for event-triggered work
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_cancel_and_emergency_stop_block_event_execution(db):
    grant = await _issue(db)
    cancelled_directive = (await _create(
        db, grant, steps=[{"action": "noop"}])).directive
    await md.notify_event(
        db, _event(message_id=101, text="Отменённое событие."), now=NOW)
    cancel = await md.cancel_directive(
        db, cancelled_directive.directive_id,
        expected_generation=cancelled_directive.generation, now=NOW)
    assert cancel.ok and cancel.directive.state == md.STATE_CANCELLED

    capture = CaptureExecutor()
    runner = md.DirectiveRunner(db, executor=capture, worker_id="stop")
    result = await runner.run_once(now=NOW + 1)
    assert result.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert capture.calls == []
    # Terminal cancel deletes pending event rows (existing contract): the
    # stored content cannot be resurrected or executed.
    assert await _rows(db, cancelled_directive.directive_id) == []

    grant2 = await _issue(db)
    stopped_directive = (await _create(
        db, grant2, steps=[{"action": "noop"}])).directive
    await md.notify_event(
        db, _event(message_id=102, text="Событие после остановки."),
        now=NOW + 2)
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="test",
        admin_verified=True, actor_user_id=USER, now=NOW + 2)
    assert stop.stopped
    result2 = await runner.run_once(now=NOW + 3)
    assert result2.blocked
    assert capture.calls == []
    final = await md.get_directive(db, stopped_directive.directive_id)
    assert final.state == md.STATE_STOPPED
