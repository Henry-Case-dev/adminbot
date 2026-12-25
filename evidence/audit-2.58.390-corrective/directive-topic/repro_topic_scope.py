"""Pre/post fix probe for AUDIT-390-DIRECTIVE-TOPIC (real compiler/matcher).

Uses real compile_plan_outcome/validate_plan and managed_directives.event_matches.
Only the scheduler model answer and Telegram source context are controlled
fixtures. Run with:
  ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python \
    evidence/audit-2.58.390-corrective/directive-topic/repro_topic_scope.py
"""
from __future__ import annotations

import asyncio
import json
import os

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
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
