"""Audit 2.58.390 directive topic scope corrective.

Covers the owner audit item 1: distinguish relative/other/whole-chat topic
scope, resolve relative references only from trusted server source context,
ground an explicit other-topic number, ask before pricing when uncertain, and
verify persisted trigger + real event cadence (duplicates, out-of-scope and
foreign-author events do not advance the fifth firing, including after a
database restart).

Real compiler/validator, panel handlers and durable directive engine are
used; only the scheduler model answer and Telegram transport are controlled
fixtures.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from handlers import shop as legacy_shop
from handlers import shop_panel as handler
from services import addressee_resolution as addrs
from services import managed_directives as md
from services import shop_panel as panel
from services import shop_task_plan as stp
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_task_plan import PlanClarificationRequired, TaskPlanRequest
from tests.test_managed_directives import _issue
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_stack,
    pending_answer,
    settings_values,
    setup,
)

MEDIA_ID = "med_" + "a" * 32
MEDIA_REF = {
    "asset_id": MEDIA_ID, "kind": "photo", "mime": "image/png",
    "filename": "source.png", "source": "reply", "message_id": 88,
    "stored": True,
}

CASES = (
    dict(
        thread_id=10, foreign_thread_id=77,
        author_id=101, author_login="member_1", author_name="Иван",
        other_id=102, other_login="member_2", other_name="Пётр",
        text="Бот, на каждое пятое сообщение @member_1 в этой теме "
             "отвечай этим фото до отмены",
    ),
    dict(
        thread_id=42, foreign_thread_id=19,
        author_id=501, author_login="lin_qa", author_name="Лина",
        other_id=777, other_login="max_ops", other_name="Максим",
        text="Бот, в этой теме на каждое пятое сообщение @lin_qa отвечай "
             "этим фото до отмены",
    ),
)


def _roster(author_id, author_login, author_name,
            other_id, other_login, other_name):
    return addrs.AddresseeRoster((
        addrs.AddresseeCandidate(
            ref=f"u{author_id}", user_id=author_id, name=author_name,
            username=author_login, membership_status="member"),
        addrs.AddresseeCandidate(
            ref=f"u{other_id}", user_id=other_id, name=other_name,
            username=other_login, membership_status="member"),
    ), identity_complete=True)


def _plan_payload(trigger):
    return {
        "steps": [{
            "action": "deliver", "text": "фото",
            "media": {"asset_id": MEDIA_ID},
            "reply_to": {"$ref": "event.message_id"},
        }],
        "trigger": trigger,
        "indefinite": True,
        "targets": {},
        "preview": {"what": "фото", "who": "в чат",
                    "when": "каждое пятое", "end": "до отмены"},
    }


class _LLM:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages.append(messages)
        if not self.answers:
            raise AssertionError("unexpected extra model call")
        answer = self.answers.pop(0)
        return (answer if isinstance(answer, str)
                else json.dumps(answer, ensure_ascii=False))


async def _compile(answer, *, text, thread_id, roster):
    order = TaskPlanRequest(
        chat_id=CHAT, buyer_user_id=BUYER, duration_seconds=3600,
        media_refs=(MEDIA_REF,), thread_id=thread_id)
    llm = _LLM(answer)
    outcome = await stp.compile_plan_outcome(
        llm=llm, order=order, text=text, tools=[], now=10_000,
        timezone="Europe/Moscow", roster=roster)
    return outcome, llm


def _matches(trigger, *, user_id, thread_id):
    return md.event_matches(trigger, {
        "event_key": f"msg:{CHAT}:{user_id}:{thread_id}:message",
        "kind": "message", "kinds": ["message"], "chat_id": CHAT,
        "user_id": user_id, "message_id": 1,
        "thread_id": thread_id, "has_media": False,
        "media_kind": "", "reply_to_bot": False, "text": "x",
    })


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=lambda c: c["author_login"])
async def test_audit_topic_variants_through_real_compiler(case):
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    text = case["text"]
    base = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5,
    }

    # "This topic": the model names the relative scope, server resolves the
    # trusted source topic; the persisted trigger keeps the real numeric id.
    current, llm = await _compile(
        _plan_payload({
            **base, "author_mention": f"@{case['author_login']}",
            "topic_scope": "current",
        }),
        text=text, thread_id=case["thread_id"], roster=roster)
    assert current.plan is not None, (current.reason, current.detail)
    trigger = current.plan["trigger"]
    assert trigger["thread_id"] == case["thread_id"]
    assert "topic_scope" not in trigger
    assert trigger["user_id"] == case["author_id"]
    prompt = "\n".join(str(m.get("content") or "")
                       for m in llm.messages[0])
    assert f"Тема чата: {case['thread_id']}" in prompt
    assert _matches(trigger, user_id=case["author_id"],
                    thread_id=case["thread_id"]) is True
    assert _matches(trigger, user_id=case["author_id"],
                    thread_id=case["foreign_thread_id"]) is False
    assert _matches(trigger, user_id=case["author_id"],
                    thread_id=None) is False
    assert _matches(trigger, user_id=case["other_id"],
                    thread_id=case["thread_id"]) is False

    # Legacy numeric shape from the model is still grounded only when it
    # agrees with the trusted source topic.
    numeric, _ = await _compile(
        _plan_payload({
            **base, "author_mention": f"@{case['author_login']}",
            "thread_id": case["thread_id"],
        }),
        text=text, thread_id=case["thread_id"], roster=roster)
    assert numeric.plan is not None, (numeric.reason, numeric.detail)
    assert numeric.plan["trigger"]["thread_id"] == case["thread_id"]

    # Omitted topic scope in a topic message must not silently widen to whole
    # chat: it asks the user before pricing/activation.
    omitted, _ = await _compile(
        _plan_payload({
            **base, "author_mention": f"@{case['author_login']}",
        }),
        text=text, thread_id=case["thread_id"], roster=roster)
    assert omitted.plan is None
    assert omitted.clarification is not None
    assert omitted.clarification.parameter == stp.TOPIC_PARAMETER
    assert f"№{case['thread_id']}" in omitted.clarification.question

    # An invented foreign topic (same request text has no such number) asks.
    invented, _ = await _compile(
        _plan_payload({
            **base, "author_mention": f"@{case['author_login']}",
            "topic_scope": "other",
            "thread_id": case["foreign_thread_id"],
        }),
        text=text, thread_id=case["thread_id"], roster=roster)
    assert invented.plan is None
    assert invented.clarification is not None
    assert invented.clarification.parameter == stp.TOPIC_PARAMETER

    # Exact audit variant: only an ID instead of the mentioned participant,
    # while topic scope is irrelevant — existing author clarification stays.
    only_id, _ = await _compile(
        _plan_payload({**base, "user_id": case["other_id"]}),
        text=text, thread_id=case["thread_id"], roster=roster)
    assert only_id.plan is None
    assert only_id.clarification is not None
    assert only_id.clarification.parameter == stp.EVENT_AUTHOR_PARAMETER


@pytest.mark.asyncio
async def test_explicit_whole_chat_is_not_auto_narrowed():
    case = CASES[0]
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    text = ("Бот, на каждое пятое сообщение @member_1 во всём чате "
            "отвечай этим фото до отмены")
    outcome, _ = await _compile(
        _plan_payload({
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "chat", "thread_id": 10,
        }),
        text=text, thread_id=10, roster=roster)
    assert outcome.plan is not None, (outcome.reason, outcome.detail)
    trigger = outcome.plan["trigger"]
    assert "thread_id" not in trigger
    assert trigger["user_id"] == case["author_id"]
    for thread in (10, 77, None):
        assert _matches(trigger, user_id=case["author_id"],
                        thread_id=thread) is True


@pytest.mark.asyncio
async def test_explicit_other_topic_works_only_there():
    case = CASES[0]
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    text = ("Бот, на каждое пятое сообщение @member_1 в теме 77 "
            "отвечай этим фото до отмены")
    outcome, _ = await _compile(
        _plan_payload({
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "other", "thread_id": 77,
        }),
        text=text, thread_id=10, roster=roster)
    assert outcome.plan is not None, (outcome.reason, outcome.detail)
    trigger = outcome.plan["trigger"]
    assert trigger["thread_id"] == 77
    assert _matches(trigger, user_id=case["author_id"], thread_id=77) is True
    assert _matches(trigger, user_id=case["author_id"], thread_id=10) is False
    assert _matches(trigger, user_id=case["author_id"],
                    thread_id=None) is False

    # Same explicit other-topic request from the main chat still resolves the
    # user-named topic number.
    main_chat, _ = await _compile(
        _plan_payload({
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "other", "thread_id": 77,
        }),
        text=text, thread_id=None, roster=roster)
    assert main_chat.plan is not None, (main_chat.reason, main_chat.detail)
    assert main_chat.plan["trigger"]["thread_id"] == 77


def test_other_topic_grounding_rejects_unrelated_or_partial_numbers():
    case = CASES[0]
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    payload = _plan_payload({
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
        "topic_scope": "other", "thread_id": 20,
    })
    for text in (
        "Бот, на каждое пятое сообщение @member_1 через 20.5 минут "
        "отвечай этим фото до отмены",
        "Бот, на каждое пятое сообщение @member_1 в 120 раз быстрее "
        "отвечай этим фото до отмены",
    ):
        result = stp.validate_plan(
            payload, allowed_tools=set(), now=10_000, roster=roster,
            request_text=text, source_thread_id=10)
        assert result.plan is None
        assert result.clarification is not None
        assert result.clarification.parameter == stp.TOPIC_PARAMETER


def test_persisted_trigger_rejects_unresolved_scope_and_accepts_numeric():
    case = CASES[0]
    raw_trigger = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
        "topic_scope": "current", "thread_id": 10,
    }
    assert md._validate_trigger(raw_trigger)[0] is None
    clean, reason = md._validate_trigger({
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "thread_id": 10,
    })
    assert clean is not None, reason
    assert clean["thread_id"] == 10
    assert "topic_scope" not in clean

    # A semantic scope on a non-event trigger is not silently dropped.
    assert md._validate_trigger({
        "kind": "interval", "every": 60, "topic_scope": "current",
    })[0] is None
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    interval = stp.validate_plan(
        {
            "steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "interval", "every": 60,
                        "topic_scope": "current"},
            "limits": {"max_runs": 1},
        },
        allowed_tools=set(), now=10_000, roster=roster,
        request_text="каждую минуту", source_thread_id=10)
    assert interval.plan is None
    assert interval.clarification is None
    assert interval.reason == stp.REASON_TRIGGER_INVALID


def test_at_condition_topic_scope_uses_source_context():
    case = CASES[0]
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    now = 10_000
    raw = {
        "steps": [{"action": "deliver", "text": "ok"}],
        "trigger": {
            "kind": "at", "at": now + 100,
            "condition": {
                "kind": "event", "event": "message", "semantic": "событие",
                "topic_scope": "current",
            },
        },
        "limits": {"max_runs": 1},
    }
    resolved = stp.validate_plan(
        raw, allowed_tools=set(), now=now, roster=roster,
        request_text="когда это случится", source_thread_id=10)
    assert resolved.plan is not None, (resolved.reason, resolved.detail)
    condition = resolved.plan["trigger"]["condition"]
    assert condition["thread_id"] == 10
    assert "topic_scope" not in condition

    raw["trigger"]["condition"] = {
        "kind": "event", "event": "message", "semantic": "событие",
    }
    omitted = stp.validate_plan(
        raw, allowed_tools=set(), now=now, roster=roster,
        request_text="когда это случится", source_thread_id=10)
    assert omitted.plan is None
    assert omitted.clarification is not None
    assert omitted.clarification.parameter == stp.TOPIC_PARAMETER


async def _persist_compiled_topic_directive(db, *, chat, roster):
    case = CASES[0]
    text = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
            "отвечай до отмены")
    answer = {
        "steps": [{"action": "deliver", "text": "готово"}],
        "trigger": {
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "current",
        },
        "indefinite": True,
        "targets": {},
    }
    order = TaskPlanRequest(
        chat_id=chat, buyer_user_id=BUYER, duration_seconds=3600,
        thread_id=10)
    outcome = await stp.compile_plan_outcome(
        llm=_LLM(answer), order=order, text=text, tools=[], now=10_000,
        timezone="Europe/Moscow", roster=roster)
    assert outcome.plan is not None, (outcome.reason, outcome.detail)
    grant = await _issue(db, chat=chat, owner=BUYER, now=1000)
    created = await md.create_directive(
        db, owner_user_id=BUYER, chat_id=chat,
        steps=[{"action": "deliver", "text": "готово"}],
        trigger=outcome.plan["trigger"], grant_id=grant.grant_id,
        grant_generation=grant.generation, indefinite=True,
        idempotency_key="audit-390-topic", now=1000)
    assert created.ok, created.reason_code
    return created.directive.directive_id


@pytest.mark.asyncio
async def test_persisted_condition_and_real_cadence_across_restart(tmp_path):
    chat = -1009002
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    path = str(tmp_path / "directive-topic-cadence.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        directive_id = await _persist_compiled_topic_directive(
            db, chat=chat, roster=roster)
        stored = await md.get_directive(db, directive_id)
        assert stored is not None
        assert stored.trigger["thread_id"] == 10
        assert stored.trigger["user_id"] == 101
        assert "topic_scope" not in stored.trigger

        def event(message_id, *, user_id=101, thread_id=10):
            return {
                "event_key": f"msg:{chat}:{message_id}:message",
                "kind": "message", "kinds": ["message"], "chat_id": chat,
                "user_id": user_id, "message_id": message_id,
                "thread_id": thread_id, "has_media": False,
                "media_kind": "", "reply_to_bot": False, "text": "x",
            }

        async def notify_message(database, message_id, *, when,
                                 user_id=101, thread_id=10):
            return await md.notify_event(
                database, event(message_id, user_id=user_id,
                                thread_id=thread_id), now=when)

        # Out-of-scope topic, foreign author and missing topic never count.
        for mid, kwargs in (
            (90, {"thread_id": 77}),
            (91, {"user_id": 102}),
            (92, {"thread_id": None}),
        ):
            result = await notify_message(
                db, mid, when=1001 + mid, **kwargs)
            assert directive_id not in result.scheduled
            assert (await md.get_directive(db, directive_id)).event_counter == 0

        # Duplicates of a valid event do not advance the counter twice.
        first = await notify_message(db, 1, when=2000)
        assert directive_id not in first.scheduled
        duplicate = await notify_message(db, 1, when=2001)
        assert directive_id in duplicate.duplicates
        assert directive_id not in duplicate.scheduled
        assert (await md.get_directive(db, directive_id)).event_counter == 1

        for mid, when in ((2, 2002), (3, 2003), (4, 2004)):
            result = await notify_message(db, mid, when=when)
            assert directive_id not in result.scheduled
        assert (await md.get_directive(db, directive_id)).event_counter == 4
    finally:
        await db.close()

    # Restart: the durable trigger/counter survive; the fifth event fires.
    db2 = DatabaseService(path)
    await db2.initialize()
    try:
        stored = await md.get_directive(db2, directive_id)
        assert stored is not None and stored.event_counter == 4
        assert stored.trigger["thread_id"] == 10

        fifth_event = {
            "event_key": f"msg:{chat}:5:message",
            "kind": "message", "kinds": ["message"], "chat_id": chat,
            "user_id": 101, "message_id": 5, "thread_id": 10,
            "has_media": False, "media_kind": "", "reply_to_bot": False,
            "text": "x",
        }
        fifth = await md.notify_event(db2, fifth_event, now=2005)
        assert fifth.scheduled == (directive_id,)
        stored = await md.get_directive(db2, directive_id)
        assert stored.event_counter == 5

        # Replay of the fifth event (same durable event key) is a duplicate,
        # not a sixth occurrence; events 6..9 do not schedule; the tenth does.
        replay = await md.notify_event(db2, fifth_event, now=2006)
        assert directive_id in replay.duplicates
        assert directive_id not in replay.scheduled
        assert (await md.get_directive(db2, directive_id)).event_counter == 5

        for mid in (6, 7, 8, 9):
            ev = {**fifth_event,
                  "event_key": f"msg:{chat}:{mid}:message",
                  "message_id": mid}
            result = await md.notify_event(db2, ev, now=2000 + mid)
            assert directive_id not in result.scheduled
        stored = await md.get_directive(db2, directive_id)
        assert stored.event_counter == 9

        tenth_event = {**fifth_event,
                       "event_key": f"msg:{chat}:10:message",
                       "message_id": 10}
        tenth = await md.notify_event(db2, tenth_event, now=2010)
        assert tenth.scheduled == (directive_id,)
        assert (await md.get_directive(db2, directive_id)).event_counter == 10
    finally:
        await db2.close()


class _SeqPanelLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages.append(messages)
        return json.dumps(self.answers.pop(0), ensure_ascii=False)


def _panel_task_stack():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    return make_stack(effects=effects, values=settings_values())


async def _panel_preview(stack, text, *, thread_id=10):
    start_message = FakeMessage("", bot=stack.bot, message_id=499)
    start_message.message_thread_id = int(thread_id)
    start_message.is_topic_message = True
    start_message.chat.is_forum = True
    await handler.shop_panel_callback(
        FakeCallback("sp:start:task:0", bot=stack.bot,
                     message=start_message))
    answer = pending_answer(text, bot=stack.bot)
    answer.message_thread_id = int(thread_id)
    answer.is_topic_message = True
    answer.chat.is_forum = True
    await handler.shop_panel_pending_input(answer)
    return handler._sessions.get(CHAT, BUYER)


async def _fake_resolve_identity(value, kind, *, chat_id, db=None, bot=None,
                                 **kwargs):
    try:
        uid = int(value)
    except (TypeError, ValueError):
        return None, "unknown_user"
    return addrs.AddresseeCandidate(
        ref=f"u{uid}", user_id=uid, name=f"У{uid}",
        username=f"user{uid}", membership_status="member"), "resolved"


@pytest.mark.asyncio
async def test_panel_topic_resolution_and_clarification_before_charge(
        monkeypatch):
    monkeypatch.setattr(
        addrs, "resolve_explicit_identity", _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    text = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
            "отвечай этим фото до отмены")
    current_payload = {
        "steps": [{"action": "deliver", "text": "фото"}],
        "trigger": {
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "current",
        },
        "indefinite": True,
        "targets": {},
    }
    omitted_payload = {
        **current_payload,
        "trigger": {
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
        },
    }
    chat_payload = {
        **current_payload,
        "trigger": {
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1",
            "topic_scope": "chat",
        },
    }
    seen_orders = []

    def make_planner(llm):
        async def planner(*, order, text):
            seen_orders.append(order.thread_id)
            outcome = await stp.compile_plan_outcome(
                llm=llm, order=order, text=text, tools=[], now=10_000,
                timezone="Europe/Moscow", roster=roster)
            if outcome.clarification is not None:
                raise PlanClarificationRequired(outcome.clarification)
            if outcome.plan is None:
                raise stp.TaskPlanUnavailable(outcome.reason)
            return outcome.plan
        return planner

    # Path A: trusted source topic resolves "current", reaches frozen order.
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    llm = _SeqPanelLLM([current_payload])
    stack.service.set_task_planner(make_planner(llm))
    try:
        session = await _panel_preview(stack, text, thread_id=10)
        assert session is not None and session.thread_id == 10
        token = session.token
        stored_plan = panel.session_task_plan(session)
        assert stored_plan is not None
        assert stored_plan["trigger"]["thread_id"] == 10
        prompt = "\n".join(str(m.get("content") or "")
                           for m in llm.messages[0])
        assert "Тема чата: 10" in prompt
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert len(stack.bot.invoices) == 1
        frozen = orders[0].quote.terms["target"]["plan"]
        assert frozen["trigger"]["thread_id"] == 10
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()

    # Path B: omitted scope asks before order/charge; the clarification answer
    # recompiles through the same planner with the trusted source topic kept,
    # and an explicit whole-chat answer keeps the chat-wide scope.
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    llm2 = _SeqPanelLLM([omitted_payload, chat_payload])
    stack.service.set_task_planner(make_planner(llm2))
    seen_orders.clear()
    try:
        session = await _panel_preview(stack, text, thread_id=10)
        assert session is not None and session.thread_id == 10
        token = session.token
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        fresh = handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "awaiting_clarification"
        assert panel.clarification_parameter(fresh) == stp.TOPIC_PARAMETER
        assert "№10" in (panel.session_task_plan_error(fresh) or {}).get(
            "question", "")

        answer = pending_answer("во весь чат", bot=stack.bot)
        answer.message_thread_id = 10
        answer.is_topic_message = True
        answer.chat.is_forum = True
        await handler.shop_panel_pending_input(answer)
        assert seen_orders == [10, 10]
        fresh = handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "preview"
        stored_plan = panel.session_task_plan(fresh)
        assert stored_plan is not None
        assert "thread_id" not in stored_plan["trigger"]
        assert stack.store.list_by_user(BUYER) == []

        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        frozen = orders[0].quote.terms["target"]["plan"]
        assert "thread_id" not in frozen["trigger"]
        assert "во весь чат" in llm2.messages[-1][-1]["content"]
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_legacy_shop_command_uses_message_topic_not_argument():
    stack = _panel_task_stack()
    setup(stack)
    legacy_shop.setup_shop(stack.service)
    seen = []

    async def planner(*, order, text):
        seen.append((order.thread_id, text))
        raise stp.TaskPlanUnavailable("capture-only")

    stack.service.set_task_planner(planner)
    try:
        topic_message = FakeMessage(
            "/shop buy task prompt=напоминание thread_id=77", bot=stack.bot)
        topic_message.message_thread_id = 10
        topic_message.is_topic_message = True
        topic_message.chat.is_forum = True
        await legacy_shop.shop_command(topic_message)

        plain_message = FakeMessage(
            "/shop buy task prompt=напоминание thread_id=77", bot=stack.bot)
        await legacy_shop.shop_command(plain_message)

        assert [item[0] for item in seen] == [10, None]
    finally:
        legacy_shop.setup_shop(None)
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


def test_web_payload_drops_client_supplied_topic():
    from web.api import shop as web_shop

    mapped = web_shop._map_web_payload({
        "text": "поручение", "thread_id": 77, "reply_to_message_id": 3,
    })
    assert "thread_id" not in mapped
    assert mapped["text"] == "поручение"
    normalized = web_shop._normalize_product_payload_compat(
        mapped, chat_id=CHAT)
    assert normalized is not None
    assert "thread_id" not in normalized
    assert normalized["text"] == "поручение"


def _action_router():
    from services.tool_router import ToolDeps, ToolRouter

    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock()))


def _action_answer(trigger):
    return {
        "steps": [{"action": "deliver", "text": "готово"}],
        "trigger": trigger,
        "indefinite": True,
        "targets": {},
    }


def _action_planner(roster, answers, seen=None):
    llm = _SeqPanelLLM(answers)

    async def planner(*, order, text):
        if seen is not None:
            seen.append(order.thread_id)
        outcome = await stp.compile_plan_outcome(
            llm=llm, order=order, text=text, tools=[], now=10_000,
            timezone="Europe/Moscow", roster=roster)
        if outcome.clarification is not None:
            raise PlanClarificationRequired(outcome.clarification)
        if outcome.plan is None:
            raise stp.TaskPlanUnavailable(outcome.reason)
        return outcome.plan

    return planner, llm


async def _action_shop_task(stack, text, *, forum_topic_id,
                            raw_thread_id=None):
    from services.tool_router import ToolContext

    raw = forum_topic_id if raw_thread_id is None else raw_thread_id
    ctx = ToolContext(
        CHAT, text, bot=stack.bot, user_id=BUYER,
        message_thread_id=raw, forum_topic_id=forum_topic_id)
    out = json.loads(await _action_router().dispatch(
        "shop_service_request",
        {"service_id": "task", "description": text, "indefinite": True},
        ctx))
    return out, ctx


@pytest.mark.asyncio
async def test_action_router_shop_request_topic_current_persists_and_counts(
        monkeypatch, tmp_path):
    monkeypatch.setattr(
        addrs, "resolve_explicit_identity", _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    text = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
            "отвечай до отмены")
    answer = _action_answer({
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
        "topic_scope": "current",
    })
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    planner, llm = _action_planner(roster, [answer, answer])
    stack.service.set_task_planner(planner)
    db = None
    try:
        out, _ctx = await _action_shop_task(
            stack, text, forum_topic_id=10, raw_thread_id=10)
        assert out["status"] == "handled", out
        assert out["effects_applied"] is False
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.thread_id == 10
        stored_plan = panel.session_task_plan(session)
        assert stored_plan is not None
        trigger = stored_plan["trigger"]
        assert trigger["thread_id"] == 10
        assert "topic_scope" not in trigger
        prompt = "\n".join(str(m.get("content") or "")
                           for m in llm.messages[0])
        assert "Тема чата: 10" in prompt
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert _matches(trigger, user_id=101, thread_id=10) is True
        assert _matches(trigger, user_id=101, thread_id=77) is False
        assert _matches(trigger, user_id=101, thread_id=None) is False
        assert _matches(trigger, user_id=102, thread_id=10) is False

        # Persist the exact plan compiled through the Action Router entry and
        # verify the durable trigger/counter count only in-scope events.
        db = DatabaseService(str(tmp_path / "router-topic.db"))
        await db.initialize()
        grant = await _issue(db, chat=CHAT, owner=BUYER, now=1000)
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "готово"}],
            trigger=trigger, grant_id=grant.grant_id,
            grant_generation=grant.generation, indefinite=True,
            idempotency_key="audit-390-router-topic", now=1000)
        assert created.ok, created.reason_code
        directive_id = created.directive.directive_id
        stored = await md.get_directive(db, directive_id)
        assert stored is not None
        assert stored.trigger["thread_id"] == 10

        def event(message_id, *, user_id=101, thread_id=10):
            return {
                "event_key": f"msg:{CHAT}:{message_id}:message",
                "kind": "message", "kinds": ["message"], "chat_id": CHAT,
                "user_id": user_id, "message_id": message_id,
                "thread_id": thread_id, "has_media": False,
                "media_kind": "", "reply_to_bot": False, "text": "x",
            }

        for mid, kwargs in (
            (90, {"thread_id": 77}),
            (91, {"user_id": 102}),
            (92, {"thread_id": None}),
        ):
            result = await md.notify_event(
                db, event(mid, **kwargs), now=1001 + mid)
            assert directive_id not in result.scheduled
        assert (await md.get_directive(
            db, directive_id)).event_counter == 0

        for mid in range(1, 6):
            result = await md.notify_event(db, event(mid), now=1100 + mid)
            if mid < 5:
                assert directive_id not in result.scheduled
            else:
                assert result.scheduled == (directive_id,)
        assert (await md.get_directive(
            db, directive_id)).event_counter == 5

        replay = await md.notify_event(db, event(5), now=1200)
        assert directive_id in replay.duplicates
        assert directive_id not in replay.scheduled
        foreign = await md.notify_event(
            db, event(93, thread_id=77), now=1201)
        assert directive_id not in foreign.scheduled
        assert (await md.get_directive(
            db, directive_id)).event_counter == 5
    finally:
        if db is not None:
            await db.close()
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", [
    {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
    },
    {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
        "topic_scope": "other", "thread_id": 77,
    },
], ids=["omitted", "foreign"])
async def test_action_router_shop_request_ambiguous_topic_clarifies(
        monkeypatch, trigger):
    monkeypatch.setattr(
        addrs, "resolve_explicit_identity", _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    text = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
            "отвечай до отмены")
    answer = _action_answer(trigger)
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    planner, _llm = _action_planner(roster, [answer, answer])
    stack.service.set_task_planner(planner)
    try:
        out, _ctx = await _action_shop_task(
            stack, text, forum_topic_id=10, raw_thread_id=10)
        assert out["status"] == "handled", out
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.thread_id == 10
        assert panel.session_task_plan(session) is None
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        # Confirming the shown preview asks the existing topic clarification
        # before any order/invoice is created.
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        fresh = handler._sessions.by_token(session.token, CHAT, BUYER)
        assert fresh is not None
        assert fresh.stage == "awaiting_clarification"
        assert panel.clarification_parameter(fresh) == stp.TOPIC_PARAMETER
        question = (panel.session_task_plan_error(fresh) or {}).get(
            "question", "")
        assert "№10" in question
        assert panel.session_task_plan(fresh) is None
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        card = stack.bot.edited[-1] if stack.bot.edited \
            else stack.bot.sent[-1]
        assert "№10" in str(card.get("text") or "")
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_action_router_shop_request_non_forum_reply_thread_control(
        monkeypatch):
    monkeypatch.setattr(
        addrs, "resolve_explicit_identity", _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    text = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
            "отвечай до отмены")
    base = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author_mention": "@member_1",
    }

    # Non-forum reply chain sets raw message_thread_id=10 but no trusted
    # forum topic: "current" must not resolve to topic 10, it asks instead.
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    planner, _llm = _action_planner(
        roster, [_action_answer({**base, "topic_scope": "current"})] * 2)
    stack.service.set_task_planner(planner)
    try:
        out, _ctx = await _action_shop_task(
            stack, text, forum_topic_id=None, raw_thread_id=10)
        assert out["status"] == "handled", out
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.thread_id is None
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        fresh = handler._sessions.by_token(session.token, CHAT, BUYER)
        assert fresh is not None
        assert fresh.stage == "awaiting_clarification"
        assert panel.clarification_parameter(fresh) == stp.TOPIC_PARAMETER
        question = (panel.session_task_plan_error(fresh) or {}).get(
            "question", "")
        assert "№10" not in question
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()

    # Explicit whole-chat scope in the same non-forum reply chain is accepted
    # and does not persist the raw reply-thread root as a forum topic.
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    chat_text = ("Бот, на каждое пятое сообщение @member_1 во всём чате "
                 "отвечай до отмены")
    planner, _llm = _action_planner(
        roster, [_action_answer({
            **base, "topic_scope": "chat", "thread_id": 10})])
    stack.service.set_task_planner(planner)
    try:
        out, _ctx = await _action_shop_task(
            stack, chat_text, forum_topic_id=None, raw_thread_id=10)
        assert out["status"] == "handled", out
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.thread_id is None
        stored_plan = panel.session_task_plan(session)
        assert stored_plan is not None
        assert "thread_id" not in stored_plan["trigger"]
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_resumed_continuation_restores_topic_without_raw_thread(
        tmp_path):
    from services import action_continuations as ac

    db = DatabaseService(str(tmp_path / "continuation-topic.db"))
    await db.initialize()
    try:
        cid = await ac.register_continuation(
            db, chat_id=CHAT, user_id=BUYER,
            thread_id=55, forum_topic_id=10,
            pending_tool="test_step",
            remaining_steps=[{
                "step_id": "after", "tool": "send_message",
                "arguments": {"text": "после"},
            }], now=100)
        assert cid
        cursor = await db.db.execute(
            "SELECT thread_id, forum_topic_id FROM action_goal_continuations "
            "WHERE continuation_id=?", (cid,))
        row = await cursor.fetchone()
        assert row is not None
        assert int(row[0]) == 55
        assert int(row[1]) == 10
        seen = []

        class _Recorder:
            async def dispatch(self, name, arguments, context):
                seen.append((name, dict(arguments),
                             getattr(context, "message_thread_id", None),
                             getattr(context, "forum_topic_id", None)))
                return json.dumps({"status": "success", "message_id": 777})

        outcomes = await ac.resume_for_target(
            db, chat_id=CHAT, user_id=BUYER, router=_Recorder(),
            continuation_id=cid,
            action_result={"status": "confirmed"}, now=110)
        assert outcomes and outcomes[0]["state"] == "done", outcomes
        assert seen and seen[0][0] == "send_message"
        assert seen[0][2] == 55
        assert seen[0][3] == 10
    finally:
        await db.close()


def test_direct_chat_trusted_topic_helper_rejects_reply_chain():
    from services import direct_chat_service as direct_chat

    forum = FakeMessage("привет", bot=None, message_id=17)
    forum.message_thread_id = 10
    forum.is_topic_message = True
    forum.chat.is_forum = True
    assert direct_chat._checkout_thread_scope(forum) == 10

    reply_chain = FakeMessage("привет", bot=None, message_id=18)
    reply_chain.message_thread_id = 10
    assert direct_chat._checkout_thread_scope(reply_chain) is None
