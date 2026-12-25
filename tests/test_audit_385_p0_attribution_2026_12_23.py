"""Audit 2.58.385 P0 attribution corrective — role and thread confirmation.

Real compiler/validator, panel handler/session path and durable directive
event matching; only the scheduler model answer and Telegram transport are
controlled.  No phrase/name/thread from the owner example is hardcoded into
product code; the matrix runs on independent participants, logins and topics.
"""
from __future__ import annotations

import json

import pytest

from services import addressee_resolution as addrs
from services import managed_directives as md
from services import shop_panel as panel
from services import shop_task_plan as stp
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_task_plan import (
    EVENT_AUTHOR_PARAMETER,
    PlanClarificationRequired,
    TaskPlanRequest,
)
from tests.test_managed_directives import _issue
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    add_effect,
    make_stack,
    pending_answer,
    settings_values,
)

MEDIA_A = "med_" + "a" * 32
MEDIA_B = "med_" + "b" * 32


def _roster(first_id, first_login, first_name,
            second_id, second_login, second_name):
    return addrs.AddresseeRoster((
        addrs.AddresseeCandidate(
            ref=f"u{first_id}", user_id=first_id, name=first_name,
            username=first_login, membership_status="member"),
        addrs.AddresseeCandidate(
            ref=f"u{second_id}", user_id=second_id, name=second_name,
            username=second_login, membership_status="member"),
    ), identity_complete=True)


CASES = [
    dict(
        author_id=101, author_login="member_1", author_name="Иван",
        other_id=102, other_login="member_2", other_name="Пётр",
        thread_id=10, foreign_thread_id=77, media_id=MEDIA_A,
        text="Бот, на каждое пятое сообщение @member_1 в этой теме "
             "отвечай этим фото до отмены",
    ),
    dict(
        author_id=501, author_login="lin_qa", author_name="Лина",
        other_id=777, other_login="max_ops", other_name="Максим",
        thread_id=42, foreign_thread_id=19, media_id=MEDIA_B,
        text="Бот, в этой теме на каждое пятое сообщение @lin_qa отвечай "
             "этим фото до отмены",
    ),
]


def _event_plan(media_id, *, trigger=None):
    return {
        "steps": [{
            "action": "deliver", "text": "фото",
            "media": {"asset_id": media_id},
            "reply_to": {"$ref": "event.message_id"},
        }],
        "trigger": trigger or {
            "kind": "event", "event": "message", "source": "message",
            "every_n": 5,
        },
        "indefinite": True,
    }


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["author_login"])
def test_event_role_and_thread_are_confirmed_and_preserved(case):
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    now = 1000
    request = case["text"]
    base_trigger = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "semantic": "сообщения указанного участника",
    }

    def validate(trigger, **kwargs):
        plan = _event_plan(case["media_id"], trigger=trigger)
        return stp.validate_plan(
            plan, allowed_tools=set(), now=now, roster=roster,
            request_text=request, **kwargs)

    # Confirmed verbatim mention: full event shape and media/reply preserved.
    confirmed = validate({**base_trigger,
                          "author_mention": f"@{case['author_login']}"})
    assert confirmed.ok, confirmed.detail
    trigger = confirmed.plan["trigger"]
    assert trigger["user_id"] == case["author_id"]
    assert trigger["event"] == "message"
    assert trigger["every_n"] == 5
    assert confirmed.plan["indefinite"] is True
    assert confirmed.plan["expires_at"] is None
    step = confirmed.plan["steps"][0]
    assert step["media"] == {"asset_id": case["media_id"]}
    assert step["reply_to"] == {"$ref": "event.message_id"}

    # Scheduler-provided id only (no author field): must not select the
    # foreign participant, with or without a reply/photo source from them.
    for kwargs in ({}, {"reply_user_id": case["other_id"]}):
        conflict = validate(
            {**base_trigger, "user_id": case["other_id"]}, **kwargs)
        assert conflict.plan is None
        assert conflict.clarification is not None
        assert conflict.clarification.parameter == EVENT_AUTHOR_PARAMETER
        ids = {item["id"] for item in conflict.clarification.options}
        assert str(case["author_id"]) in ids
        assert str(case["other_id"]) not in ids

    # Omitted author and id: restriction recovered from the verified named
    # person, not dropped to whole-chat and not taken from the foreign reply.
    recovered = validate({**base_trigger}, reply_user_id=case["other_id"])
    assert recovered.ok, recovered.detail
    assert recovered.plan["trigger"]["user_id"] == case["author_id"]
    assert recovered.plan["indefinite"] is True

    # author=reply with a foreign photo author must not override the named
    # event author.
    conflict_reply = validate(
        {**base_trigger, "author": "reply"},
        reply_user_id=case["other_id"])
    assert conflict_reply.plan is None
    assert conflict_reply.clarification is not None
    assert conflict_reply.clarification.parameter == EVENT_AUTHOR_PARAMETER

    # Thread scope survives validation and matching.
    scoped = validate({**base_trigger,
                       "author_mention": f"@{case['author_login']}",
                       "thread_id": case["thread_id"]},
                      source_thread_id=case["thread_id"])
    assert scoped.ok, scoped.detail
    assert scoped.plan["trigger"]["thread_id"] == case["thread_id"]
    validated_trigger, reason = md._validate_trigger(
        scoped.plan["trigger"])
    assert validated_trigger is not None, reason
    assert validated_trigger["thread_id"] == case["thread_id"]

    match_base = {
        "kind": "message", "chat_id": CHAT,
        "user_id": case["author_id"], "message_id": 1,
    }
    assert md.event_matches(
        scoped.plan["trigger"], {**match_base,
                                 "thread_id": case["thread_id"]}) is True
    assert md.event_matches(
        scoped.plan["trigger"], {**match_base,
                                 "thread_id": case["foreign_thread_id"]}) is False
    assert md.event_matches(
        scoped.plan["trigger"], {**match_base, "thread_id": None}) is False
    assert md.event_matches(
        scoped.plan["trigger"],
        {**match_base, "user_id": case["other_id"],
         "thread_id": case["thread_id"]}) is False


class _PlanLLM:
    def __init__(self, answer):
        self.answer = answer
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages.append(messages)
        return (self.answer if isinstance(self.answer, str)
                else json.dumps(self.answer, ensure_ascii=False))


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=lambda c: c["author_login"])
async def test_compile_plan_outcome_binds_role_thread_and_media(case):
    roster = _roster(
        case["author_id"], case["author_login"], case["author_name"],
        case["other_id"], case["other_login"], case["other_name"])
    media_ref = {
        "asset_id": case["media_id"], "kind": "photo",
        "mime": "image/png", "filename": "foreign.png",
        "source": "reply", "message_id": 88, "stored": True,
    }
    order = TaskPlanRequest(
        chat_id=CHAT, buyer_user_id=BUYER, duration_seconds=3600,
        media_refs=(media_ref,), reply_user_id=case["other_id"],
        reply_message_id=88, reply_username=case["other_login"],
        reply_name=case["other_name"], thread_id=case["thread_id"])
    wrong = _event_plan(case["media_id"], trigger={
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "user_id": case["other_id"],
        "thread_id": case["thread_id"],
    })
    llm_wrong = _PlanLLM(wrong)
    outcome = await stp.compile_plan_outcome(
        llm=llm_wrong, order=order, text=case["text"], tools=[],
        now=10_000, timezone="Europe/Moscow", roster=roster)
    assert outcome.plan is None
    assert outcome.clarification is not None
    assert outcome.clarification.parameter == EVENT_AUTHOR_PARAMETER
    prompt = "\n".join(str(m.get("content") or "")
                       for m in llm_wrong.messages[0])
    assert f"Тема чата: {case['thread_id']}" in prompt

    recovered = _event_plan(case["media_id"], trigger={
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "thread_id": case["thread_id"],
    })
    outcome2 = await stp.compile_plan_outcome(
        llm=_PlanLLM(recovered), order=order, text=case["text"], tools=[],
        now=10_000, timezone="Europe/Moscow", roster=roster)
    assert outcome2.ok, (outcome2.reason, outcome2.detail)
    plan = outcome2.plan
    assert plan["trigger"]["user_id"] == case["author_id"]
    assert plan["trigger"]["thread_id"] == case["thread_id"]
    assert plan["trigger"]["every_n"] == 5
    assert plan["indefinite"] is True
    assert plan["steps"][0]["media"] == {"asset_id": case["media_id"]}
    assert plan["steps"][0]["reply_to"] == {"$ref": "event.message_id"}


def test_group_wide_preserved_and_ambiguous_roles_ask_not_widen():
    roster = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(
            ref="u101", user_id=101, name="Алексей",
            username="alex_alpha", membership_status="member"),
        addrs.AddresseeCandidate(
            ref="u102", user_id=102, name="Алексей",
            username="alex_beta", membership_status="member"),
    ), identity_complete=True)
    now = 1000
    base = _event_plan(MEDIA_A)

    # No concrete person named -> legitimate whole-chat directive stays.
    plain = stp.validate_plan(
        base, allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай этим фото на каждое пятое сообщение")
    assert plain.ok and "user_id" not in plain.plan["trigger"]

    # A foreign photo reply must not invent an author for a group-wide rule.
    replied = stp.validate_plan(
        base, allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай этим фото на каждое пятое сообщение",
        reply_user_id=102)
    assert replied.ok and "user_id" not in replied.plan["trigger"]

    # Ambiguous shared name: omitted author asks with both real options,
    # never silently widens and never chooses one.
    ambiguous_trigger = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5,
    }
    ambiguous = stp.validate_plan(
        _event_plan(MEDIA_A, trigger=ambiguous_trigger),
        allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай на каждое пятое сообщение Алексея")
    assert ambiguous.plan is None
    assert ambiguous.clarification is not None
    assert ambiguous.clarification.parameter == EVENT_AUTHOR_PARAMETER
    assert {item["id"] for item in ambiguous.clarification.options} == {
        "101", "102"}

    # author=all would widen a concrete named author -> clarify.
    all_named = stp.validate_plan(
        _event_plan(MEDIA_A, trigger={
            **ambiguous_trigger, "author": "all"}),
        allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай на сообщения @alex_alpha")
    assert all_named.plan is None and all_named.clarification is not None

    # Explicit author=all with no named author still clears restriction.
    all_plain = stp.validate_plan(
        _event_plan(MEDIA_A, trigger={
            **ambiguous_trigger, "author": "all", "user_id": 102}),
        allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай на каждое пятое сообщение")
    assert all_plain.ok and "user_id" not in all_plain.plan["trigger"]

    # Recipient-only named person is not silently copied into the author
    # role; explicit author=all keeps the legitimate whole-chat event.
    target_plan = _event_plan(MEDIA_A, trigger=ambiguous_trigger)
    target_plan["targets"] = {"addressed_ref": "u102"}
    recipient_only = stp.validate_plan(
        target_plan, allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай @alex_beta на каждое пятое сообщение")
    assert recipient_only.plan is None
    assert recipient_only.clarification is not None
    assert recipient_only.clarification.parameter == EVENT_AUTHOR_PARAMETER

    target_group = _event_plan(MEDIA_A, trigger={
        **ambiguous_trigger, "author": "all"})
    target_group["targets"] = {"addressed_ref": "u102"}
    target_group = stp.validate_plan(
        target_group, allowed_tools=set(), now=now, roster=roster,
        request_text="Отвечай @alex_beta на каждое пятое сообщение")
    assert target_group.ok
    assert "user_id" not in target_group.plan["trigger"]
    assert target_group.plan["targets"]["addressed_user_id"] == 102


def test_role_selection_contexts_do_not_overwrite_each_other():
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    now = 1000
    request = "Бот, на каждое пятое сообщение @member_1 в этой теме отвечай фото"
    raw = _event_plan(MEDIA_A, trigger={
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "author": "reply", "thread_id": 10,
    })
    raw["targets"] = {"addressed_ref": "u101"}
    result = stp.validate_plan(
        raw, allowed_tools=set(), now=now, roster=roster,
        request_text=request, reply_user_id=102,
        selected_author_user_id=101, selected_addressee_user_id=102,
        source_thread_id=10)
    assert result.ok, result.detail
    assert result.plan["trigger"]["user_id"] == 101
    assert result.plan["targets"]["addressed_user_id"] == 102
    assert result.plan["trigger"]["thread_id"] == 10

    # A stale author selection that contradicts the current request text is
    # discarded: the newly named participant (or the grounded reply evidence)
    # decides the author role instead of the old id.
    result2 = stp.validate_plan(
        raw, allowed_tools=set(), now=now, roster=roster,
        request_text=request, reply_user_id=101,
        selected_author_user_id=102, selected_addressee_user_id=101,
        source_thread_id=10)
    assert result2.ok, result2.detail
    assert result2.plan["trigger"]["user_id"] == 101
    assert result2.plan["targets"]["addressed_user_id"] == 101


def test_stale_selection_recovery_and_named_role_ambiguity():
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    now = 1000
    base = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5,
    }

    def validate(trigger, *, text, targets=None, **kwargs):
        raw = _event_plan(MEDIA_A, trigger=trigger)
        if targets is not None:
            raw["targets"] = targets
        return stp.validate_plan(
            raw, allowed_tools=set(), now=now, roster=roster,
            request_text=text, **kwargs)

    # Previously confirmed author 101, then text is edited to name the other
    # participant: the stale selection must not keep author 101.
    changed = validate(
        {**base, "thread_id": 10},
        text="Бот, отвечай на сообщения @member_2 в этой теме",
        selected_author_user_id=101, source_thread_id=10)
    assert changed.ok, changed.detail
    assert changed.plan["trigger"]["user_id"] == 102

    # Two explicitly named author candidates: neither a model-supplied id
    # nor a single mention may silently pick one.
    two_named = "Отвечай на сообщения @member_1 и @member_2 на каждое пятое"
    for trigger in ({**base, "user_id": 101},
                    {**base, "author_mention": "@member_1"}):
        ambiguous = validate(trigger, text=two_named)
        assert ambiguous.plan is None
        assert ambiguous.clarification is not None
        assert ambiguous.clarification.parameter == EVENT_AUTHOR_PARAMETER
        assert {item["id"] for item in ambiguous.clarification.options} == {
            "101", "102"}

    # A named recipient is not proof of the event author role: a model-supplied
    # id equal to that recipient must be clarified, not grounded.
    recipient_text = "Отвечай @member_2 на каждое пятое сообщение"
    leakage = validate(
        {**base, "user_id": 102}, text=recipient_text,
        targets={"addressed_mention": "@member_2"})
    assert leakage.plan is None
    assert leakage.clarification is not None
    assert leakage.clarification.parameter == EVENT_AUTHOR_PARAMETER

    # Omitted recipient role with another explicitly named participant is not
    # silently dropped: it requires clarification first, then recovers the
    # recipient once the author role is confirmed, without copying the author
    # into the recipient role.
    two_roles_text = "Отвечай @member_2 на сообщения @member_1"
    clarify = validate(
        {**base, "author_mention": "@member_1"}, text=two_roles_text,
        targets={})
    assert clarify.plan is None
    assert clarify.clarification is not None
    assert clarify.clarification.parameter == EVENT_AUTHOR_PARAMETER
    recovered = validate(
        {**base, "author_mention": "@member_1"}, text=two_roles_text,
        targets={}, selected_author_user_id=101)
    assert recovered.ok, recovered.detail
    assert recovered.plan["trigger"]["user_id"] == 101
    assert recovered.plan["targets"]["addressed_user_id"] == 102

    # A sole named event author with no recipient named keeps the legitimate
    # broad recipient scope instead of inventing a recipient.
    sole = validate(
        {**base, "author_mention": "@member_1"},
        text="Отвечай на каждое пятое сообщение @member_1", targets={})
    assert sole.ok, sole.detail
    assert sole.plan["trigger"]["user_id"] == 101
    assert "addressed_user_id" not in sole.plan["targets"]


def test_recipient_mention_and_author_variants_do_not_leak_author_role():
    roster = _roster(501, "lin_qa", "Лина", 777, "max_ops", "Максим")
    now = 1000
    base = {
        "kind": "event", "event": "message", "source": "message",
        "every_n": 5, "thread_id": 10,
    }

    def validate(trigger, *, text, targets=None, **kwargs):
        raw = _event_plan(MEDIA_A, trigger=trigger)
        if targets is not None:
            raw["targets"] = targets
        kwargs.setdefault("source_thread_id", 10)
        return stp.validate_plan(
            raw, allowed_tools=set(), now=now, roster=roster,
            request_text=text, **kwargs)

    recipient_text = "Отвечай @max_ops на каждое пятое сообщение"
    targets = {"addressed_mention": "@max_ops"}
    # Recommended author_mention naming the recipient, plus consistent
    # direct-id/ref/numeric/plain variants, must clarify instead of grounding
    # the recipient as the event author.
    variants = (
        ({**base, "author_mention": "@max_ops"}, recipient_text),
        ({**base, "author_mention": "max_ops"}, recipient_text),
        ({**base, "author_ref": "u777"}, recipient_text),
        ({**base, "user_id": 777}, recipient_text),
        ({**base, "author": "777"},
         "Отвечай @max_ops на сообщения 777 на каждое пятое"),
        ({**base, "author": "max_ops"}, recipient_text),
    )
    for trigger, text in variants:
        result = validate(trigger, text=text, targets=targets)
        assert result.plan is None, trigger
        assert result.clarification is not None, trigger
        assert result.clarification.parameter == EVENT_AUTHOR_PARAMETER

    # A ref pointing at the same recipient identity does not cancel the leak
    # guard: the recipient role still owns that id.
    same_ref = validate(
        {**base, "author_mention": "@max_ops"}, text=recipient_text,
        targets={"addressed_ref": "u777"})
    assert same_ref.plan is None
    assert same_ref.clarification is not None
    assert same_ref.clarification.parameter == EVENT_AUTHOR_PARAMETER

    # A swapped addressed_ref pointing at the other participant leaves the
    # recipient role unconfirmed: the direct current @username stays
    # authoritative for the author role and the thread scope is preserved.
    swapped_text = "Бот @max_ops пишет — на каждое сообщение @max_ops"
    swapped_targets = {"addressed_ref": "u501"}
    for trigger in (
        {**base, "author": "u501", "author_mention": "@max_ops"},
        {**base, "author_mention": "@max_ops"},
        {**base, "author_ref": "u777"},
    ):
        swapped = validate(
            trigger, text=swapped_text, targets=swapped_targets)
        assert swapped.ok, (trigger, swapped.detail)
        assert swapped.plan["trigger"]["user_id"] == 777
        assert swapped.plan["trigger"]["thread_id"] == 10

    # Another explicitly named author still resolves independently of the
    # recipient and keeps the thread scope.
    split_text = ("Отвечай @max_ops на сообщения @lin_qa на каждое пятое "
                  "сообщение")
    split = validate(
        {**base, "author_mention": "@lin_qa"}, text=split_text,
        targets=targets)
    assert split.ok, split.detail
    assert split.plan["trigger"]["user_id"] == 501
    assert split.plan["trigger"]["thread_id"] == 10
    assert split.plan["targets"]["addressed_user_id"] == 777

    # Explicit user button selection for the author role is preserved.
    chosen = validate(
        {**base}, text=recipient_text, targets=targets,
        selected_author_user_id=777)
    assert chosen.ok, chosen.detail
    assert chosen.plan["trigger"]["user_id"] == 777


@pytest.mark.asyncio
async def test_compiled_thread_scope_persists_and_gates_event_cadence(tmp_path):
    db = DatabaseService(str(tmp_path / "thread-scope.db"))
    await db.initialize()
    try:
        chat = -1009001
        grant = await _issue(db, chat=chat, owner=BUYER, now=1000)
        roster = _roster(101, "source_user", "Иван", 102, "photo_user", "Пётр")
        plan = stp.validate_plan(
            _event_plan(MEDIA_A, trigger={
                "kind": "event", "event": "message", "source": "message",
                "every_n": 5, "author_mention": "@source_user",
                "thread_id": 10,
            }),
            allowed_tools=set(), now=1000, roster=roster,
            request_text="Бот, на каждое пятое сообщение @source_user в этой "
                         "теме отвечай фото до отмены",
            source_thread_id=10)
        assert plan.ok, plan.detail
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=chat,
            steps=[{"action": "deliver", "text": "фото"}],
            trigger=plan.plan["trigger"],
            grant_id=grant.grant_id, grant_generation=grant.generation,
            indefinite=True, idempotency_key="thread-scope-1", now=1000)
        assert created.ok, created.reason_code
        stored = await md.get_directive(db, created.directive.directive_id)
        assert stored.trigger["thread_id"] == 10
        assert stored.trigger["user_id"] == 101
        directive_id = created.directive.directive_id

        def event(message_id, *, user_id=101, thread_id=10):
            return {
                "event_key": f"msg:{chat}:{message_id}:message",
                "kind": "message", "kinds": ["message"], "chat_id": chat,
                "user_id": user_id, "message_id": message_id,
                "thread_id": thread_id, "has_media": False,
                "media_kind": "", "reply_to_bot": False, "text": "x",
            }

        # Foreign topic and foreign author do not consume the cadence.
        ignored_topic = await md.notify_event(
            db, event(90, thread_id=77), now=1001)
        ignored_user = await md.notify_event(
            db, event(91, user_id=102, thread_id=10), now=1002)
        assert directive_id not in ignored_topic.scheduled
        assert directive_id not in ignored_user.scheduled
        for mid, when in ((1, 2000), (2, 2001), (3, 2002), (4, 2003)):
            res = await md.notify_event(
                db, event(mid), now=when)
            assert directive_id not in res.scheduled
        fifth = await md.notify_event(db, event(5), now=2004)
        assert fifth.scheduled == (directive_id,)
        stored = await md.get_directive(db, directive_id)
        assert stored.event_counter == 5
    finally:
        await db.close()


class _PanelCompilerLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def generate(self, messages, **kwargs):
        self.calls.append(messages)
        return json.dumps(self.payload, ensure_ascii=False)


def _panel_task_stack():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    return make_stack(effects=effects, values=settings_values())


async def _panel_preview(stack, text, *, thread_id=10):
    from handlers import shop_panel as handler
    from tests.test_shop_panel import FakeMessage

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


@pytest.mark.asyncio
async def test_panel_confirms_author_role_before_charge(monkeypatch):
    from handlers import shop_panel as handler
    from tests.test_shop_panel import setup

    monkeypatch.setattr(
        addrs, "resolve_explicit_identity",
        _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    request = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
               "отвечай этим фото до отмены")
    payload = {
        "steps": [{"action": "deliver", "text": "фото",
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": {"kind": "event", "event": "message", "source": "message",
                    "every_n": 5, "user_id": 102, "thread_id": 10},
        "indefinite": True,
        "targets": {},
    }
    llm = _PanelCompilerLLM(payload)

    async def planner(*, order, text):
        outcome = await stp.compile_plan_outcome(
            llm=llm, order=order, text=text, tools=[], now=10_000,
            timezone="Europe/Moscow", roster=roster)
        if outcome.clarification is not None:
            raise PlanClarificationRequired(outcome.clarification)
        if outcome.plan is None:
            raise stp.TaskPlanUnavailable(outcome.reason)
        return outcome.plan

    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    stack.service.set_task_planner(planner)
    try:
        await _panel_preview(stack, request)
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None
        token = session.token
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        fresh = handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "awaiting_clarification"
        assert panel.clarification_parameter(fresh) == EVENT_AUTHOR_PARAMETER
        assert {item["id"] for item in
                (panel.session_task_plan_error(fresh) or {}).get(
                    "options", ())} == {"101"}

        await handler.shop_panel_callback(
            FakeCallback(f"sp:tst:{token}:101", bot=stack.bot))
        chosen = handler._sessions.by_token(token, CHAT, BUYER)
        assert chosen is not None
        assert chosen.task_author_user_id == 101
        assert chosen.task_addressee_user_id is None
        assert chosen.stage == "preview"
        assert stack.store.list_by_user(BUYER) == []

        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert len(stack.bot.invoices) == 1
        frozen = orders[0].quote.terms["target"]["plan"]
        assert frozen["trigger"]["user_id"] == 101
        assert frozen["trigger"]["thread_id"] == 10
        assert frozen["trigger"]["every_n"] == 5
        assert frozen["indefinite"] is True
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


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
async def test_panel_edit_invalidates_previous_role_selection(monkeypatch):
    from handlers import shop_panel as handler
    from tests.test_shop_panel import setup

    monkeypatch.setattr(
        addrs, "resolve_explicit_identity",
        _fake_resolve_identity)
    roster = _roster(101, "member_1", "Иван", 102, "member_2", "Пётр")
    first_request = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
                     "отвечай этим фото до отмены")
    edited_request = ("Бот, на каждое пятое сообщение @member_2 в этой теме "
                      "отвечай этим фото до отмены")
    wrong = {
        "steps": [{"action": "deliver", "text": "фото",
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": {"kind": "event", "event": "message", "source": "message",
                    "every_n": 5, "user_id": 102, "thread_id": 10},
        "indefinite": True,
        "targets": {},
    }
    omitted = {
        "steps": [{"action": "deliver", "text": "фото",
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": {"kind": "event", "event": "message", "source": "message",
                    "every_n": 5, "thread_id": 10},
        "indefinite": True,
        "targets": {},
    }
    calls = {"count": 0}
    seen_orders = []

    async def planner(*, order, text):
        seen_orders.append((text, order.selected_author_user_id,
                            order.selected_addressee_user_id))
        calls["count"] += 1
        payload = wrong if calls["count"] == 1 else omitted
        outcome = await stp.compile_plan_outcome(
            llm=_PanelCompilerLLM(payload), order=order, text=text,
            tools=[], now=10_000, timezone="Europe/Moscow", roster=roster)
        if outcome.clarification is not None:
            raise PlanClarificationRequired(outcome.clarification)
        if outcome.plan is None:
            raise stp.TaskPlanUnavailable(outcome.reason)
        return outcome.plan

    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)
    stack.service.set_task_planner(planner)
    try:
        await _panel_preview(stack, first_request)
        session = handler._sessions.get(CHAT, BUYER)
        assert session is not None
        token = session.token
        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        fresh = handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "awaiting_clarification"
        assert panel.clarification_parameter(fresh) == EVENT_AUTHOR_PARAMETER

        await handler.shop_panel_callback(
            FakeCallback(f"sp:tst:{token}:101", bot=stack.bot))
        chosen = handler._sessions.by_token(token, CHAT, BUYER)
        assert chosen is not None
        assert chosen.task_author_user_id == 101
        assert chosen.stage == "preview"

        # Natural edit flow: leave the preview, answer with a new description
        # naming the other participant.  The old confirmed role selection
        # belongs to the previous text edition and must not survive.
        await handler.shop_panel_callback(
            FakeCallback(f"sp:e:{token}", bot=stack.bot))
        editing = handler._sessions.by_token(token, CHAT, BUYER)
        assert editing is not None
        assert editing.stage == "awaiting_description"
        assert editing.task_author_user_id is None
        assert editing.task_addressee_user_id is None

        edited_answer = pending_answer(edited_request, bot=stack.bot)
        edited_answer.message_thread_id = 10
        edited_answer.is_topic_message = True
        edited_answer.chat.is_forum = True
        await handler.shop_panel_pending_input(edited_answer)
        edited = handler._sessions.by_token(token, CHAT, BUYER)
        assert edited is not None
        assert edited.description == edited_request
        assert edited.task_author_user_id is None
        assert edited.task_addressee_user_id is None
        assert seen_orders[-1] == (edited_request, None, None)

        await handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        frozen = orders[0].quote.terms["target"]["plan"]
        assert frozen["trigger"]["user_id"] == 102
        assert frozen["trigger"]["thread_id"] == 10
        assert frozen["trigger"]["every_n"] == 5
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_panel_role_button_only_changes_selected_role(
        monkeypatch):
    from handlers import shop_panel as handler
    from tests.test_shop_panel import setup

    monkeypatch.setattr(
        addrs, "resolve_explicit_identity", _fake_resolve_identity)
    handler._panel_service = None
    handler._sessions = panel.SessionStore()
    stack = _panel_task_stack()
    setup(stack)

    async def planner(*, order, text):
        return {
            "steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "event", "event": "message",
                        "user_id": 101, "every_n": 5},
            "indefinite": True,
            "targets": {"addressed_user_id": 101},
        }

    stack.service.set_task_planner(planner)
    try:
        session = await handler._sessions.run_async(
            "create", chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.TASK, duration_seconds=3600,
            stage="awaiting_clarification", panel_message_id=701)
        session.description = "Отвечай @member_1"
        session.task_author_user_id = 101
        session.task_addressee_user_id = 101
        panel.set_session_task_plan_error(
            session, kind="clarification", parameter="addressee",
            question="Кого ты имеешь в виду?",
            options=({"id": "102", "label": "Пётр"},))
        await handler._sessions.run_async("save", session)
        await handler.shop_panel_callback(
            FakeCallback(f"sp:tst:{session.token}:102", bot=stack.bot))
        fresh = handler._sessions.by_token(session.token, CHAT, BUYER)
        assert fresh is not None
        assert fresh.task_addressee_user_id == 102
        assert fresh.task_author_user_id == 101
    finally:
        stack.store.close()
        handler._panel_service = None
        handler.reset_shop_panel_state()

@pytest.mark.asyncio
async def test_panel_store_persists_both_role_choices(tmp_path):
    from services.shop_panel_store import SQLitePanelDraftStore

    store = SQLitePanelDraftStore(str(tmp_path / "roles.db"),
                                  now_fn=lambda: NOW)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.TASK,
            duration_seconds=3600, stage="awaiting_clarification",
            panel_message_id=701, thread_id=10)
        session.description = "поручение"
        session.task_author_user_id = 101
        session.task_addressee_user_id = 102
        store.save(session)
        stored = store.by_token_any(session.token)
        assert stored is not None
        assert stored.task_author_user_id == 101
        assert stored.task_addressee_user_id == 102
        assert stored.thread_id == 10
    finally:
        store.close()
