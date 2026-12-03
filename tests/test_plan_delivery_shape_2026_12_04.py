"""LP-ARCH A (04.12.2026) — delivery shape comes from the validated L1 plan.

Contract: ``plans/reports/lp-arch-contracts-2026-12-04.md`` A.1/A.3/A.4/A.5,
corrected by ``plans/reports/lp-arch-contracts-review-2026-12-04.md`` F1-F4.
The model decides the number of messages; code validates the enum and sends
the planned parts. No phrase dictionaries anywhere: the same executor runs
for any wording, and text is never inspected to infer the shape.

Tests are contract-first: real ``normalize_l1_plan``/``_send_direct_answer``,
real Direct turn with the existing fake Telegram/L1 transports.
"""
from __future__ import annotations

import json

import pytest

from services import direct_l1 as l1


def _raw(**over) -> dict:
    data = {"action": "reply", "reaction": None, "response_act": "answer",
            "extent": "auto", "tone": "inherit",
            "emotional_mirroring": "none", "structure": "chat",
            "delivery_hint": "plain", "tool_policy": "none",
            "capabilities_needed": [], "needs_clarification": False,
            "clarification_target": None, "confidence": 0.9}
    data.update(over)
    return data


# ── schema / normalization ──────────────────────────────────────────────────

def test_normalize_defaults_are_single():
    plan = l1.normalize_l1_plan(_raw())
    assert plan.delivery_shape == "single"
    assert plan.reply_to_part == "first"


@pytest.mark.parametrize("value", ["batch", "", None, 7, ["multi"], "MULTI!"])
def test_unknown_delivery_shape_falls_back_to_single(value):
    plan = l1.normalize_l1_plan(_raw(delivery_shape=value))
    assert plan.delivery_shape == "single"


def test_delivery_shape_multi_and_reply_part_are_closed_enums():
    plan = l1.normalize_l1_plan(_raw(delivery_shape="multi",
                                     reply_to_part="each"))
    assert plan.delivery_shape == "multi"
    assert plan.reply_to_part == "each"
    unknown = l1.normalize_l1_plan(_raw(reply_to_part="all"))
    assert unknown.reply_to_part == "first"


def test_plan_delivery_is_multi_requires_a_semantic_source():
    plan = l1.normalize_l1_plan(_raw(delivery_shape="multi"))
    assert plan.source == "llm"
    assert l1.plan_delivery_is_multi(plan) is True
    plan.source = "fallback"
    assert l1.plan_delivery_is_multi(plan) is False
    assert l1.plan_delivery_is_multi(None) is False


# ── executor: real sends, ids, interval, reply placement ────────────────────

class _Bot:
    def __init__(self):
        self.sent: list[dict] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append({"chat_id": int(chat_id), "text": str(text),
                          **dict(kwargs)})
        return _Sent(5000 + len(self.sent))


class _Sent:
    def __init__(self, message_id):
        self.message_id = message_id


async def _send(bot, text, reply_to=None, **kwargs):
    from services import direct_chat_service as dcs
    return await dcs.DirectChatService._send_direct_answer(
        bot, -1001234567890, text, reply_to, **kwargs)


@pytest.mark.asyncio
async def test_multi_sends_real_separate_messages_and_returns_first_id():
    bot = _Bot()
    first = await _send(bot, "один\n\nдва\n\nтри", separate=True)
    assert [item["text"] for item in bot.sent] == ["один", "два", "три"]
    assert first == 5001


@pytest.mark.asyncio
async def test_reply_is_only_on_the_first_part_by_default():
    bot = _Bot()
    await _send(bot, "один\n\nдва\n\nтри", 4242, separate=True)
    assert bot.sent[0].get("reply_to_message_id") == 4242
    assert bot.sent[1].get("reply_to_message_id") is None
    assert bot.sent[2].get("reply_to_message_id") is None


@pytest.mark.asyncio
async def test_reply_to_part_each_replies_every_part():
    bot = _Bot()
    await _send(bot, "один\n\nдва", 4242, separate=True,
                reply_to_part="each")
    assert [item.get("reply_to_message_id") for item in bot.sent] == [
        4242, 4242]


@pytest.mark.asyncio
async def test_media_keeps_a_single_delivery():
    bot = _Bot()
    await _send(bot, "один\n\nдва\n\nтри", separate=True, media=True)
    assert len(bot.sent) == 1


@pytest.mark.asyncio
async def test_plain_response_document_does_not_disable_multi():
    """F1: ResponseDocument is always present; it must not block multi."""
    from services import response_document as rd
    bot = _Bot()
    doc = rd.document_from_answer("один\n\nдва")
    await _send(bot, "один\n\nдва", separate=True, document=doc)
    assert [item["text"] for item in bot.sent] == ["один", "два"]


@pytest.mark.asyncio
async def test_durable_gate_stops_the_remaining_parts():
    calls: list[int] = []

    async def _gate(chat_id):
        calls.append(int(chat_id))
        return len(calls) < 2          # allow one further part, then stop

    bot = _Bot()
    first = await _send(bot, "один\n\nдва\n\nтри", separate=True,
                        live_gate=_gate)
    assert [item["text"] for item in bot.sent] == ["один", "два"]
    assert first == 5001


@pytest.mark.asyncio
async def test_gate_error_is_fail_closed_for_the_rest():
    async def _gate(chat_id):
        raise RuntimeError("store unavailable")

    bot = _Bot()
    await _send(bot, "один\n\nдва\n\nтри", separate=True, live_gate=_gate)
    assert [item["text"] for item in bot.sent] == ["один"]


# ── real Direct turn: plan-shaped, outage and planner-shaped smoke ──────────

def _plan(**over) -> str:
    return json.dumps(_raw(**over), ensure_ascii=False)


@pytest.mark.asyncio
async def test_direct_turn_splits_only_when_the_plan_says_multi(
        tmp_path, monkeypatch):
    from tests.test_p0t_reply_target import _run

    _svc, bot, _db, _msg = await _run(
        tmp_path, monkeypatch, plan=_plan(delivery_shape="multi"),
        text="Дай материал фрагментами, каждый фрагмент отдельно.",
        answer="а\n\nб\n\nв")
    assert [item["text"] for item in bot.sent] == ["а", "б", "в"]

    _svc, bot2, _db2, _msg2 = await _run(
        tmp_path, monkeypatch, plan=_plan(delivery_shape="single"),
        text="Дай материал фрагментами, каждый фрагмент отдельно.",
        answer="а\n\nб\n\nв")
    assert [item["text"] for item in bot2.sent] == ["а\n\nб\n\nв"]


@pytest.mark.asyncio
async def test_l1_outage_delivers_exactly_one_message(tmp_path, monkeypatch):
    """F2: the lexical fallback is gone; an explicit request is not detected.

    This is a documented fail-closed behaviour change, not byte parity.
    """
    from tests.test_p0t_reply_target import _run

    _svc, bot, _db, _msg = await _run(
        tmp_path, monkeypatch, plan=None,
        l1_error=RuntimeError("planner unavailable"),
        text="Пришли три факта отдельными сообщениями.",
        answer="а\n\nб\n\nв")
    assert [item["text"] for item in bot.sent] == ["а\n\nб\n\nв"]


@pytest.mark.parametrize("text", [
    "Разложи это на реплики, по одной мысли в каждой.",
    "Хочу получить ответ кусками, а не простынёй.",
    "Выдай серию коротких сообщений вместо цельного текста.",
])
@pytest.mark.asyncio
async def test_planner_shaped_multi_smoke_has_no_phrasing_dependency(
        tmp_path, monkeypatch, text):
    """Raw planner JSON goes through the real parser; code never reads text."""
    parsed = l1.parse_l1_plan(_plan(delivery_shape="multi"))
    assert parsed is not None and parsed.delivery_shape == "multi"
    from tests.test_p0t_reply_target import _run

    _svc, bot, _db, _msg = await _run(
        tmp_path, monkeypatch, plan=_plan(delivery_shape="multi"),
        text=text, answer="первое\n\nвторое")
    assert [item["text"] for item in bot.sent] == ["первое", "второе"]


@pytest.mark.asyncio
async def test_l1_disabled_delivers_exactly_one_message(tmp_path, monkeypatch):
    """Fallback plan source is never a multi decision."""
    from tests.test_p0t_reply_target import _run

    _svc, bot, _db, _msg = await _run(
        tmp_path, monkeypatch, plan=None, l1_enabled=False,
        text="Пришли три факта отдельными сообщениями.",
        answer="а\n\nб\n\nв")
    assert [item["text"] for item in bot.sent] == ["а\n\nб\n\nв"]
