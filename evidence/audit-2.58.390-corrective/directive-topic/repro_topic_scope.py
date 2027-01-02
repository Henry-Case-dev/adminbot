"""Pre/post fix probe for AUDIT-390-DIRECTIVE-TOPIC (real compiler/matcher).

Uses real compile_plan_outcome/validate_plan and managed_directives.event_matches.
Only the scheduler model answer and Telegram source context are controlled
fixtures. Run with:
  ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python \
    evidence/audit-2.58.390-corrective/directive-topic/repro_topic_scope.py
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from unittest.mock import MagicMock

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")

from services import addressee_resolution as addrs
from services import managed_directives as md
from services import shop_task_plan as stp
from services.shop_task_plan import TaskPlanRequest

CHAT = -1001234567890
BUYER = 900
AUTHOR = 101
OTHER = 102
THREAD = 10
FOREIGN = 77
MEDIA = "med_" + "a" * 32
TEXT = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
        "отвечай этим фото до отмены")
TEXT_OTHER = ("Бот, на каждое пятое сообщение @member_1 в теме 77 "
              "отвечай этим фото до отмены")
TEXT_CHAT = ("Бот, на каждое пятое сообщение @member_1 во всём чате "
             "отвечай этим фото до отмены")
ACTION_TEXT = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
               "отвечай до отмены")
ACTION_CHAT_TEXT = ("Бот, на каждое пятое сообщение @member_1 во всём чате "
                    "отвечай до отмены")


def roster():
    return addrs.AddresseeRoster((
        addrs.AddresseeCandidate(
            ref="u101", user_id=AUTHOR, name="Иван",
            username="member_1", membership_status="member"),
        addrs.AddresseeCandidate(
            ref="u102", user_id=OTHER, name="Пётр",
            username="member_2", membership_status="member"),
    ), identity_complete=True)


def plan(trigger):
    return {
        "steps": [{"action": "deliver", "text": "фото",
                   "media": {"asset_id": MEDIA},
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": trigger,
        "indefinite": True,
        "targets": {},
        "preview": {"what": "фото", "who": "в чат",
                    "when": "каждое пятое", "end": "до отмены"},
    }


class PlanLLM:
    def __init__(self, answer):
        self.answer = answer
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages.append(messages)
        return json.dumps(self.answer, ensure_ascii=False)


async def compile_variant(trigger, *, text=TEXT, thread_id=THREAD):
    order = TaskPlanRequest(
        chat_id=CHAT, buyer_user_id=BUYER, duration_seconds=0,
        media_refs=({"asset_id": MEDIA, "kind": "photo",
                     "mime": "image/png", "filename": "a.png",
                     "source": "message", "stored": True},),
        thread_id=thread_id)
    llm = PlanLLM(plan(trigger))
    outcome = await stp.compile_plan_outcome(
        llm=llm, order=order, text=text, tools=[], now=10_000,
        timezone="Europe/Moscow", roster=roster())
    if outcome.clarification is not None:
        return {"outcome": "clarification",
                "parameter": outcome.clarification.parameter,
                "question": outcome.clarification.question}
    if outcome.plan is None:
        return {"outcome": "rejected", "reason": outcome.reason,
                "detail": outcome.detail}
    trig = outcome.plan["trigger"]
    base = {"kind": "message", "kinds": ["message"], "chat_id": CHAT,
            "user_id": AUTHOR, "message_id": 1, "text": "x",
            "source": "message"}
    matches = {
        "topic_10": md.event_matches(trig, {**base, "thread_id": THREAD}),
        "topic_77": md.event_matches(trig, {**base, "thread_id": FOREIGN}),
        "no_topic": md.event_matches(trig, {**base, "thread_id": None}),
    }
    return {"outcome": "plan", "trigger": trig, "matches": matches}


async def _fake_resolve_identity(value, kind, *, chat_id, db=None, bot=None,
                                 **kwargs):
    try:
        uid = int(value)
    except (TypeError, ValueError):
        return None, "unknown_user"
    return addrs.AddresseeCandidate(
        ref=f"u{uid}", user_id=uid, name=f"У{uid}",
        username=f"user{uid}", membership_status="member"), "resolved"


def _action_answer(trigger):
    return {
        "steps": [{"action": "deliver", "text": "готово"}],
        "trigger": trigger,
        "indefinite": True,
        "targets": {},
    }


def _stored_error(session):
    state = getattr(session, "task_plan_state", None)
    if isinstance(state, dict):
        error = state.get("error")
        if isinstance(error, dict):
            return error
    return {}


async def action_router_variant(trigger, *, text=ACTION_TEXT,
                                 trusted_topic=THREAD, raw_thread=THREAD):
    """Real ToolRouter.shop_service_request -> panel -> compile_task_plan.

    On the base revision ToolContext had no normalized forum topic field, so
    only the raw transport ``message_thread_id`` was passed (matching the old
    DirectChatService call).  On the fixed revision the normalized trusted
    forum topic is supplied too, matching the new wiring.
    """
    from handlers import shop_panel as shop_panel_handler
    from services import shop_panel as panel_service
    from services import shop_task_plan as shop_plan
    from services.shop_catalog import ProductKey
    from services.shop_execution import ShopEffectRegistry
    from services.tool_router import ToolContext, ToolDeps, ToolRouter
    from tests.test_shop_panel import (
        FakeCallback, add_effect, make_stack, settings_values, setup,
    )

    shop_panel_handler._panel_service = None
    shop_panel_handler._sessions = panel_service.SessionStore()
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = make_stack(effects=effects, values=settings_values())
    setup(stack)
    llm = PlanLLM(_action_answer(trigger))
    seen_orders = []

    async def planner(*, order, plan_text=None, text=None):
        # Panel planner signature is keyword-only (order=..., text=...).
        actual_text = text if text is not None else plan_text
        seen_orders.append(order.thread_id)
        outcome = await shop_plan.compile_plan_outcome(
            llm=llm, order=order, text=actual_text, tools=[], now=10_000,
            timezone="Europe/Moscow", roster=roster())
        if outcome.clarification is not None:
            raise shop_plan.PlanClarificationRequired(outcome.clarification)
        if outcome.plan is None:
            raise shop_plan.TaskPlanUnavailable(outcome.reason)
        return outcome.plan

    original_resolver = addrs.resolve_explicit_identity
    addrs.resolve_explicit_identity = _fake_resolve_identity
    try:
        stack.service.set_task_planner(planner)
        ctx_kwargs = {
            "bot": stack.bot, "user_id": BUYER,
            "message_thread_id": raw_thread,
        }
        if "forum_topic_id" in inspect.signature(ToolContext).parameters:
            ctx_kwargs["forum_topic_id"] = trusted_topic
        ctx = ToolContext(CHAT, text, **ctx_kwargs)
        router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock()))
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "task", "description": text,
             "indefinite": True},
            ctx))
        session = shop_panel_handler._sessions.get(CHAT, BUYER)
        result = {
            "dispatch_status": out.get("status"),
            "trusted_context_supplied": "forum_topic_id" in ctx_kwargs,
            "raw_message_thread_id": raw_thread,
            "trusted_forum_topic": trusted_topic,
            "session_thread_id": (getattr(session, "thread_id", None)
                                  if session is not None else None),
            "planner_seen_thread_ids": seen_orders,
        }
        if session is None:
            return result
        if panel_service.session_task_plan(session) is None:
            await shop_panel_handler.shop_panel_callback(
                FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
            session = shop_panel_handler._sessions.by_token(
                session.token, CHAT, BUYER) or session
        plan_state = panel_service.session_task_plan(session)
        error = _stored_error(session)
        result.update({
            "stage": getattr(session, "stage", None),
            "clarification_parameter": (
                str(error.get("parameter") or "") or None),
            "question": (str(error.get("question") or "") or None),
            "plan_trigger": (plan_state.get("trigger")
                             if isinstance(plan_state, dict) else None),
            "orders": len(stack.store.list_by_user(BUYER)),
            "invoices": len(stack.bot.invoices),
        })
        if isinstance(plan_state, dict) and isinstance(
                plan_state.get("trigger"), dict):
            trig = plan_state["trigger"]
            base = {"kind": "message", "kinds": ["message"],
                    "chat_id": CHAT, "user_id": AUTHOR, "message_id": 1,
                    "text": "x", "source": "message"}
            result["matches"] = {
                "topic_10": md.event_matches(
                    trig, {**base, "thread_id": THREAD}),
                "topic_77": md.event_matches(
                    trig, {**base, "thread_id": FOREIGN}),
                "no_topic": md.event_matches(
                    trig, {**base, "thread_id": None}),
            }
        return result
    finally:
        addrs.resolve_explicit_identity = original_resolver
        stack.store.close()
        shop_panel_handler._panel_service = None
        shop_panel_handler.reset_shop_panel_state()


async def main():
    base = {"kind": "event", "event": "message", "source": "message",
            "every_n": 5, "author_mention": "@member_1"}
    variants = {
        "model_topic_10_legacy_number": (TEXT, {**base, "thread_id": THREAD}),
        "model_topic_current_semantic": (TEXT, {**base,
                                                 "topic_scope": "current"}),
        "model_topic_omitted": (TEXT, dict(base)),
        "model_topic_77_invented": (TEXT, {**base, "thread_id": FOREIGN}),
        "model_other_topic_77_grounded": (
            TEXT_OTHER, {**base, "topic_scope": "other",
                         "thread_id": FOREIGN}),
        "model_topic_chat_explicit": (
            TEXT_CHAT, {**base, "topic_scope": "chat"}),
        "model_only_id_102": (
            TEXT, {"kind": "event", "event": "message", "source": "message",
                   "every_n": 5, "user_id": OTHER}),
    }
    results = {}
    for name, (text, trigger) in variants.items():
        results[name] = await compile_variant(trigger, text=text)
    action_base = {"kind": "event", "event": "message",
                   "source": "message", "every_n": 5,
                   "author_mention": "@member_1"}
    action_variants = {
        "action_router_current_topic": (
            {**action_base, "topic_scope": "current"},
            ACTION_TEXT, THREAD, THREAD),
        "action_router_omitted_topic": (
            dict(action_base), ACTION_TEXT, THREAD, THREAD),
        "action_router_ungrounded_other_77": (
            {**action_base, "topic_scope": "other", "thread_id": FOREIGN},
            ACTION_TEXT, THREAD, THREAD),
        "action_router_non_forum_reply_current": (
            {**action_base, "topic_scope": "current"},
            ACTION_TEXT, None, THREAD),
        "action_router_non_forum_reply_chat": (
            {**action_base, "topic_scope": "chat"},
            ACTION_CHAT_TEXT, None, THREAD),
    }
    for name, (trigger, text, trusted, raw) in action_variants.items():
        results[name] = await action_router_variant(
            trigger, text=text, trusted_topic=trusted, raw_thread=raw)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
