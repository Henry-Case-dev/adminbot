"""D2 (live 2.58.340, SEM-D-FEEDBACK): first recheck sees the just-closed result.

Owner source: direct-chat self-correction/feedback (§5.2/§3) and the live
defect confirmed on 2.58.340: a natural failed vote (0:0, result message
«провалилось… эффект не применён, оплаты не было») followed by a dispute turn
produced a first recheck that enumerated only an old readable window, omitted
the just-closed result and did not use the current-state source. A later turn
with ``get_current_state`` answered correctly, proving the data was retrievable.

This test uses REAL services (``DatabaseService`` + ``ToolRouter`` +
``DirectChatService`` methods); only the Telegram transport objects are doubles.
It proves:

* the correction frame ALWAYS carries the most recent own delivered outputs
  before the trigger, even when the readable window ends hours earlier;
* a genuinely limited read discloses partial coverage honestly and still keeps
  the failed-vote delivery visible;
* a recheck turn forces the existing read-only ``get_current_state`` capability
  with ``include_history`` through the same router/authorization path, and the
  rejected vote is present in the tool evidence of the FIRST recheck;
* active-vs-failed wording (no active effects ≠ no failed votes) is kept.

TEST-LIFECYCLE: CONTRACT (owner=DIRECT-CHAT-SEMANTIC-P0-01/D2).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from services import direct_execution as dx
from services import direct_l1 as l1
from services import hot_config
from services import shop_votes
from services.canonical_context import SpeechProjection
from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from tests.test_direct_chat import FakeMemory, _make_service, _message

CHAT_ID = -1007782
BOT_ID = 424242
NOW = int(time.time())

_FAILED_RESULT = ("Голосование по заявке провалилось: за 0, против 0; "
                  "эффект не применён, оплаты не было")
_POLL_QUESTION = "Замутить LightWorker на 1 час?"


class _Cache:
    def __init__(self, values):
        self.values = values

    def get(self, key, default=None):
        return self.values.get(key, default)


@pytest.fixture
def speech_on():
    saved = hot_config.get_config_cache()
    hot_config.set_config_cache(
        _Cache({"flags.context_speech_projection": True}))
    yield
    hot_config.set_config_cache(saved)


def _window_row(tg_id, *, ts, text="обсуждали модерацию"):
    return {
        "id": tg_id + 90_000, "tg_message_id": tg_id, "chat_id": CHAT_ID,
        "user_id": 11, "author_name": "Никита", "text": text,
        "timestamp": ts, "reply_to_id": None, "media_type": "text",
        "is_forward": 0, "forward_source": "", "quote_text": None,
        "quote_author_id": None,
    }


def _trigger(text, *, message_id=1298):
    message = _message(text=text, message_id=message_id)
    message.chat.type = "supergroup"
    message.reply_to_message = None
    message.quote = None
    message.date = datetime.fromtimestamp(NOW, tz=timezone.utc)
    message.from_user.id = 11
    message.from_user.first_name = "Никита"
    return message


async def _real_db(tmp_path, name: str) -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    # initialize() owns the schema; this is an idempotent explicit anchor for
    # the table used by the current-state vote history.
    await db.db.execute(shop_votes.SHOP_VOTES_DDL)
    await db.db.commit()
    return db


async def _record_failed_vote_result(db: DatabaseService) -> None:
    """Just-closed 0:0 vote: rejected terminal row + its delivered result."""
    await db.db.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("vote-d2-failed", "moderation", "o-d2", "g-d2", CHAT_ID,
         "chat:%d" % CHAT_ID, 7, 1, shop_votes.VOTE_REJECTED, "{}",
         _POLL_QUESTION, NOW - 1, NOW - 600, NOW - 1))
    await db.db.commit()
    # Poll and delivered result are ordinary bot outputs; the readable chat
    # window in this scenario does NOT contain them (it lags behind).
    await db.record_bot_output(
        chat_id=CHAT_ID, bot_user_id=BOT_ID, tg_message_id=1291,
        sent_at=NOW - 600, output_kind="other",
        content_text=_POLL_QUESTION, correlation_id="vote-poll")
    await db.record_bot_output(
        chat_id=CHAT_ID, bot_user_id=BOT_ID, tg_message_id=1297,
        sent_at=NOW - 60, output_kind="other",
        content_text=_FAILED_RESULT, correlation_id="vote-result")


def _correction_attrs(frame: str) -> dict:
    import re
    found = re.search(r"<Correction_Frame\s([^>]*)>", frame)
    assert found is not None, frame
    return dict(re.findall(r'(\w+)="([^"]*)"', found.group(1)))


@pytest.mark.asyncio
async def test_first_recheck_contains_recent_failed_vote_and_honest_window(
        tmp_path, speech_on):
    """Frame: recent own output outside the readable window is still present."""
    db = await _real_db(tmp_path, "d2-frame.db")
    try:
        await _record_failed_vote_result(db)
        # A later ordinary delivery is the "last own output" (the disputed
        # claim); the failed result must still appear in the own-history block,
        # not only where the claim happens to be.
        await db.record_bot_output(
            chat_id=CHAT_ID, bot_user_id=BOT_ID, tg_message_id=1296,
            sent_at=NOW - 30, output_kind="direct_reply",
            content_text="Готово.", correlation_id="later-reply")
        # The readable human window STARTS after the just-closed result (live
        # shape: the chat table did not carry the bot's poll/result deliveries).
        # The recent own-output tail is therefore independent of the window start.
        window = [
            _window_row(1200, ts=NOW - 20),
            _window_row(1210, ts=NOW - 10),
        ]
        svc = _make_service(memory=FakeMemory(window=window), db=db,
                            bot_id=BOT_ID, bot_username="probe_bot")
        frame, facts = await svc._build_correction_frame(
            chat_id=CHAT_ID,
            message=_trigger("Бот, перепроверь: правда, что провалов и "
                             "отмен не было?"),
            window=window, chain=[], projection=SpeechProjection(run_id="d2"),
            suffix_map={})
        assert "<Correction_Frame" in frame
        # The just-closed failed vote IS visible in the first recheck.
        assert "провалилось" in frame
        assert "эффект не применён" in frame
        attrs = _correction_attrs(frame)
        assert int(attrs["own_outputs"]) >= 2
        assert attrs["own_coverage"] == "full"
        # Coverage is stated as an actual range, not "all of today".
        assert "видимое окно реплик людей" in frame
        assert "прочитана полностью" in frame
        # Active effects and failed/cancelled states stay distinct.
        assert ("Отсутствие активных эффектов не означает отсутствия" in frame)
        # The undisputed earlier delivery is not duplicated as history.
        assert frame.count(_FAILED_RESULT.split(":")[0]) == 1
        assert facts.get("own_outputs")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_limited_read_discloses_partial_coverage_without_hiding_event(
        tmp_path, speech_on):
    """Genuinely limited ledger read → honest partial coverage, event kept."""
    db = await _real_db(tmp_path, "d2-limited.db")
    try:
        await _record_failed_vote_result(db)

        class _LimitedDB:
            """Same DB but without the raw ledger reader (honest fallback)."""

            def __init__(self, inner):
                self.inner = inner

            async def list_recent_bot_outputs(self, chat_id, limit=20,
                                              kinds=None):
                return await self.inner.list_recent_bot_outputs(
                    chat_id, limit=limit, kinds=kinds)

            async def get_smart_message_by_tg_id(self, chat_id, tg):
                return None

            async def get_protected_facts(self, chat_id, user_name,
                                          include_chat_level=True):
                return []

            async def last_bot_replies(self, chat_id, limit, now):
                return []

            async def get_user_tone_preset(self, chat_id, user_id):
                return None

        window = [_window_row(1200, ts=NOW - 3 * 3600)]
        svc = _make_service(memory=FakeMemory(window=window),
                            db=_LimitedDB(db), bot_id=BOT_ID,
                            bot_username="probe_bot")
        frame, _facts = await svc._build_correction_frame(
            chat_id=CHAT_ID,
            message=_trigger("Бот, перепроверь, что там было?"),
            window=window, chain=[], projection=SpeechProjection(run_id="d2"),
            suffix_map={})
        attrs = _correction_attrs(frame)
        assert attrs["own_coverage"] in ("limited", "unavailable", "partial")
        assert "не заявляй, что провалившихся голосований" in frame
        # The recent own delivery is still shown (honest limited, not hidden).
        assert "провалилось" in frame
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_recheck_turn_forces_current_state_with_history_first(
        tmp_path):
    """Tool selection: recheck reads current state incl. terminal history."""
    db = await _real_db(tmp_path, "d2-state.db")
    try:
        await _record_failed_vote_result(db)
        router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                     db=db))
        from services.direct_chat_service import DirectChatService
        svc = object.__new__(DirectChatService)
        svc.tool_router = router
        svc.db = db
        svc.bot_id = BOT_ID
        svc.llm = None

        plan = l1.L1Plan(action="reply", execution_mode="simple_tools",
                         capabilities_needed=(), recheck=True)
        state_schema = {
            "type": "function",
            "function": {"name": "get_current_state", "description": "",
                         "parameters": {"type": "object", "properties": {}}},
        }
        ctx = ToolContext(CHAT_ID, "Бот, перепроверь историю за сегодня",
                          user_id=7, turn_as_of=NOW,
                          correlation_id="d2-state-run")
        raw = await svc._l1_tool_phase(
            None, ctx, query="Бот, перепроверь историю за сегодня",
            lore_enabled=True, image_enabled=False, temperature=None,
            chat_id=CHAT_ID, correlation_id="d2-state-run",
            l1_plan=plan, response_plan=None, fallback_meta={}, time_line="",
            tool_schemas=[state_schema], recheck=True)
        assert raw is not None, "recheck tool-phase must execute the state read"
        assert ctx.recheck_state is True
        sources = [s for s in (raw.evidence_sources or ())
                   if s.tool == "get_current_state"]
        assert sources, "get_current_state was not executed on the recheck"
        content = sources[0].content or ""
        # Terminal history is only present when include_history was passed.
        assert "vote-d2-failed" in content
        assert '"rejected"' in content
        # The Writer's tool context carries the same fact.
        assert "vote-d2-failed" in (raw.tool_context or "")
    finally:
        await db.close()


def test_without_recheck_no_history_is_forced():
    """Negative: ordinary current-state read does not request history."""
    plan = l1.L1Plan(action="reply", execution_mode="simple_tools",
                     capabilities_needed=("current_state",))
    ctx = ToolContext(CHAT_ID, "что сейчас в работе?", user_id=7)
    steps, _limits = dx.derive_simple_steps(
        plan, query="что сейчас в работе?", ctx=ctx,
        announced={"get_current_state"})
    state_steps = [s for s in steps if s["tool"] == "get_current_state"]
    assert state_steps
    assert "include_history" not in state_steps[0]["arguments"]


@pytest.mark.asyncio
async def test_recheck_subset_announces_current_state(monkeypatch):
    """Recheck adds the existing state tool to the LIVE resolved subset."""
    import services.direct_chat_service as dcs

    state_schema = {
        "type": "function",
        "function": {"name": "get_current_state", "description": "",
                     "parameters": {"type": "object", "properties": {}}},
    }
    history_schema = {
        "type": "function",
        "function": {"name": "get_recent_history", "description": "",
                     "parameters": {"type": "object", "properties": {}}},
    }

    async def _active(chat_id, lore, image):
        return [history_schema, state_schema]

    monkeypatch.setattr(dcs, "active_tools_for_chat", _active)
    svc = object.__new__(dcs.DirectChatService)
    plan = l1.L1Plan(action="reply", execution_mode="simple_tools",
                     capabilities_needed=("chat_history",),
                     confidence=0.9, confidence_bucket="high")
    names, _rejected = await svc._l1_tool_subset(
        CHAT_ID, "d2-subset", True, False, plan,
        announced={"get_recent_history"}, recheck=True)
    resolved = {s["function"]["name"] for s in names}
    assert "get_current_state" in resolved
    assert "get_recent_history" in resolved


@pytest.mark.asyncio
async def test_neutral_reply_to_bot_still_reads_state_but_hides_frame(
        monkeypatch, speech_on):
    """Order-of-computation: structural frame signal is captured pre-filter.

    A neutral reply to the bot (``own_claim_relevant=false``) must still run
    ``get_current_state(include_history=True)`` (read-only evidence), while the
    ``<Correction_Frame>`` text stays hidden from the Writer payload (2.58.317).
    """
    from tests.test_asap7_direct_l1 import (
        _FakeLLM, _FakeRouter, _bot_reply, _drive, _plan_json, _window)

    router = _FakeRouter(
        outputs={"get_current_state": "STATE: rejected vote 0:0"})
    llm = _FakeLLM(
        l1=_plan_json(own_claim_relevant=False, response_act="answer"),
        l2="не знаю, о ком речь")
    memory = FakeMemory(window=_window([("Никита", "они тогда поссорились")]))
    svc, _react, bot, msg, user = _drive(
        monkeypatch, "напомни, из-за чего они тогда посрались",
        reply=_bot_reply(772, "FEEDBACK-D1: тестовый отчёт про конфликт"),
        llm=llm, tool_router=router, memory=memory,
        real_user_content=True)
    await svc.handle(bot, msg, user)

    state_calls = [d for d in router.dispatched
                   if d["tool"] == "get_current_state"]
    assert state_calls, router.dispatched
    assert state_calls[0]["arguments"].get("include_history") is True
    # The frame text remains hidden from the model (neutral turn).
    user_content = "\n".join(
        str(m.get("content")) for m in llm.last_messages("l2_writer")
        if m.get("role") == "user")
    assert "<Correction_Frame" not in user_content
    assert "оспаривают" not in user_content


@pytest.mark.asyncio
async def test_reply_to_human_does_not_read_state(monkeypatch, speech_on):
    """Negative: an ordinary Reply-to-human is not a recheck of own output.

    A participant-subject correction frame (Reply to another person) must not
    trigger ``get_current_state`` / ``include_history`` even though a frame
    object is built before the relevance filter.
    """
    from tests.test_asap7_direct_l1 import (
        _FakeLLM, _FakeRouter, _drive, _plan_json, _window)

    human_reply = _message(text="я тогда сказал другое", message_id=773)
    human_reply.from_user.id = 777
    human_reply.from_user.first_name = "Олег"
    router = _FakeRouter(
        outputs={"get_current_state": "STATE: rejected vote 0:0"})
    llm = _FakeLLM(
        l1=_plan_json(own_claim_relevant=False, response_act="answer"),
        l2="тогда ты говорил про другое")
    memory = FakeMemory(window=_window([("Никита", "они тогда поссорились")]))
    svc, _react, bot, msg, user = _drive(
        monkeypatch, "а что я тогда говорил?",
        reply=human_reply, llm=llm, tool_router=router, memory=memory,
        real_user_content=True)
    await svc.handle(bot, msg, user)

    assert [d for d in router.dispatched
            if d["tool"] == "get_current_state"] == [], router.dispatched
    assert not any("include_history" in d["arguments"]
                   for d in router.dispatched)
    user_content = "\n".join(
        str(m.get("content")) for m in llm.last_messages("l2_writer")
        if m.get("role") == "user")
    assert "STATE: rejected vote" not in user_content
