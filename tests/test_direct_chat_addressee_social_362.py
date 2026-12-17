"""DIRECT-CHAT-ADDRESSEE-SOCIAL-01 deterministic regressions.

Covers the owner directive plans/owner_inputs/2026-12-17-direct-chat-addressee-
social.md at contract level without provider calls:
* trusted live current/reply-parent refs independent of the history window;
* canonical refs (no Telegram id printed as msg:<db id>);
* distinct speaker / reply-parent author / quoted author / semantic addressee;
* lossless delivery classification and one-shot semantic repair;
* target validation (visible, present, active, fresh/anchor, addressee match),
  no reassignment to trigger/neighbour;
* outgoing receipts: only the actually applied Telegram reply is written to
  bot_replies/bot_reply_parents/ledger; rich/stripped targets write no link;
* Writer receives resolved delivery/addressee/roles; evidence budget uses the
  same plan block;
* tool/free-task/material-author targets are not the speech addressee.
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest

from services import chat_delivery_decision as cdd
from services import direct_chat_service as dcs
from services import direct_execution as dx
from services import direct_l1 as l1
from services import outgoing_delivery_links as odl
from services import social_turn_frame as stf
from services import turn_message_refs as tmrefs
from services import turn_trace as ttrace
from services.database import DatabaseService

CHAT = -1001234567890
USER = 501
OTHER = 502
THIRD = 503


async def _db(tmp_path, name="social362.db") -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


async def _insert(db, *, tg_id: int, user_id: int = USER, text: str = "текст",
                  age_s: int = 10, chat_id: int = CHAT,
                  message_state: str | None = None,
                  reply_to_id: int | None = None) -> int:
    cur = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "media_type, author_name, is_forward, tg_message_id, reply_to_id, "
        "message_state) VALUES (?, ?, ?, ?, 'text', ?, 0, ?, ?, ?)",
        (user_id, chat_id, text, int(time.time()) - int(age_s),
         f"u{user_id}", tg_id, reply_to_id, message_state))
    await db.db.commit()
    return int(cur.lastrowid)


def _live_message(*, tg_id: int, user_id: int, text: str = "вопрос",
                  reply=None, quote_text=None):
    m = MagicMock()
    m.message_id = tg_id
    m.text = text
    m.caption = None
    m.photo = None
    m.chat = SimpleNamespace(id=CHAT, type="supergroup")
    m.from_user = SimpleNamespace(id=user_id, first_name=f"user{user_id}",
                                  username=None)
    m.reply_to_message = reply
    m.quote = SimpleNamespace(text=quote_text) if quote_text else None
    return m


def _plan(**over):
    data = {"action": "reply", "response_act": "answer", "extent": "auto",
            "confidence": 0.9, "delivery": "chat"}
    data.update(over)
    plan = l1.normalize_l1_plan(data)
    assert plan is not None
    return plan


# ── 1. trusted refs independent of window / canonical refs ────────────────

@pytest.mark.asyncio
async def test_trusted_refs_independent_of_history_window(tmp_path):
    db = await _db(tmp_path)
    try:
        cur_id = await _insert(db, tg_id=7001, user_id=USER,
                               text="текущее")
        par_id = await _insert(db, tg_id=7000, user_id=OTHER,
                               text="родитель")
        parent = _live_message(tg_id=7000, user_id=OTHER, text="родитель")
        msg = _live_message(tg_id=7001, user_id=USER, text="текущее",
                            reply=parent, quote_text="выделенный фрагмент")
        # Window intentionally trimmed and contains neither row.
        refs = await tmrefs.build_turn_message_refs(
            db, CHAT, msg, window=[{"id": 999, "tg_message_id": 9999,
                                    "user_id": THIRD, "text": "фон",
                                    "timestamp": 100}],
            alias_resolver=None)
        assert refs.current.row_id == cur_id
        assert refs.reply_parent.row_id == par_id
        assert refs.current.label == f"[msg:{cur_id}]"
        assert refs.reply_parent.label == f"[msg:{par_id}]"
        assert refs.reply_parent.author_user_id == OTHER
        assert refs.quote_text == "выделенный фрагмент"
        assert refs.quote_author_user_id == OTHER
        assert refs.is_anchor(row_id=par_id)
        assert refs.is_allowed_target(refs.ref_by_row_id(par_id))
        text = l1.build_l1_context(
            query="а что он сказал?", current_question="а что он сказал?",
            reply_block="родитель", window=[
                {"id": 999, "tg_message_id": 9999, "user_id": THIRD,
                 "author_name": "фон", "text": "фон", "timestamp": 100,
                 "media_type": "text", "reply_to_id": None}],
            trigger_message_id=7001, reply_to_message_id=7000,
            with_ids=True, preallocated=False, budget_tokens=4000,
            trusted_refs=refs)
        assert f"[msg:{cur_id}]" in text.split("[СООБЩЕНИЕ]", 1)[1]
        assert f"[msg:{par_id}]" in text.split(
            f"[{l1.L1_REPLY_SECTION}]", 1)[1]
        assert "reply-родитель" in text.split("[УЧАСТНИКИ]", 1)[1]
        assert "адресат [user:502]" not in text
    finally:
        await db.close()


def test_window_reply_edge_never_prints_tg_as_msg():
    rows = [
        {"id": 11, "user_id": 1, "author_name": "Аня", "text": "привет",
         "reply_to_id": None},
        {"id": 12, "user_id": 2, "author_name": "Боря", "text": "ответ",
         "reply_to_id": 11},
    ]
    lines = l1.render_window_lines(rows, 10, with_ids=True)
    assert "(ответ на tg:11)" in lines[1]
    assert "msg:11" not in lines[1]
    # When the parent exists in the window by tg_message_id, canonical msg:<id>
    # is used.
    rows2 = [
        {"id": 11, "tg_message_id": 50, "user_id": 1,
         "author_name": "Аня", "text": "привет", "reply_to_id": None},
        {"id": 12, "tg_message_id": 51, "user_id": 2,
         "author_name": "Боря", "text": "ответ", "reply_to_id": 50},
    ]
    lines2 = l1.render_window_lines(rows2, 10, with_ids=True)
    assert "(ответ на msg:11)" in lines2[1]


# ── 2. distinct roles in SocialTurnFrame / Writer plan ─────────────────────

@pytest.mark.asyncio
async def test_social_roles_distinct_reply_parent_not_addressee():
    parent = _live_message(tg_id=555, user_id=OTHER, text="чужая реплика")
    msg = _live_message(tg_id=900, user_id=USER, text="бот, глянь",
                        reply=parent, quote_text="фрагмент")
    frame = await stf.build_social_turn_frame(
        chat_id=CHAT, message=msg,
        bundle=SimpleNamespace(reply_addressee=str(OTHER),
                               quoted_speaker=str(THIRD),
                               ambiguities=(), branch=()))
    assert frame.speaker_user_id == USER
    assert frame.reply_parent_author_user_id == OTHER
    assert frame.addressed_user_id is None        # L1 chooses it, not bundle
    assert frame.quote_author_user_id == THIRD    # quoted author slot
    assert frame.reply_parent_ref == "[tg:555]"
    hint = stf.render_writer_hint(frame)
    assert "говорящий [user:501]" in hint
    assert "смысловой адресат" not in hint
    assert "автор reply-родителя [user:502]" in hint
    assert "автор цитаты [user:503]" in hint
    assert "reply-родитель [tg:555]" in hint
    # An explicit semantic addressee comes only from its own source
    # (initiative opportunity), never inferred from the reply parent.
    frame2 = await stf.build_social_turn_frame(
        chat_id=CHAT, message=msg,
        opportunity={"addressee_user_id": THIRD})
    assert frame2.addressed_user_id == THIRD
    assert frame2.reply_parent_author_user_id == OTHER
    assert "смысловой адресат [user:503]" in stf.render_writer_hint(frame2)
    # Plain chat with no reply/quote/addressing stays empty (payload parity).
    plain = _live_message(tg_id=901, user_id=USER, text="просто болтовня")
    frame3 = await stf.build_social_turn_frame(chat_id=CHAT, message=plain)
    assert stf.render_writer_hint(frame3) == ""


# ── 3. lossless delivery classification / repair / resolution ──────────────

def test_classify_delivery_lossless():
    chat = _plan(delivery="chat")
    assert cdd.classify_delivery(chat).decision == cdd.DEC_EXPLICIT_CHAT
    assert cdd.delivery_validation_error(chat) == ""
    reply = _plan(delivery="reply", target_message_id=10)
    assert cdd.classify_delivery(reply).decision == cdd.DEC_EXPLICIT_REPLY
    assert cdd.delivery_validation_error(reply) == ""
    missing_simple = _plan(delivery=None)
    assert cdd.classify_delivery(missing_simple).decision == cdd.DEC_UNRESOLVED
    assert cdd.delivery_validation_error(missing_simple) == ""  # no 2nd call
    missing_targeted = _plan(delivery=None, target_message_id=10)
    assert cdd.classify_delivery(missing_targeted).decision == cdd.DEC_UNRESOLVED
    assert "delivery" in cdd.delivery_validation_error(missing_targeted)
    reply_no_target = _plan(delivery="reply")
    assert (cdd.classify_delivery(reply_no_target).decision
            == cdd.DEC_UNRESOLVED)
    assert "target_message_id" in cdd.delivery_validation_error(reply_no_target)
    legacy = l1.fallback_plan("вопрос")
    assert cdd.classify_delivery(legacy).decision == cdd.DEC_LEGACY
    assert cdd.reply_binding_requested(_plan(delivery="reply",
                                             target_message_id=10)) is True
    assert cdd.reply_binding_requested(Chat := _plan(
        delivery="chat", target_user_id=USER)) is False
    assert cdd.plan_delivery_is_semantic(legacy) is False
    assert cdd.plan_delivery_is_semantic(Chat) is True


@pytest.mark.asyncio
async def test_resolve_delivery_matrix_no_reassignment(tmp_path):
    db = await _db(tmp_path, "resolve.db")
    try:
        visible_id = await _insert(db, tg_id=8001, user_id=OTHER,
                                   text="видимое", age_s=10)
        visible_id2 = await _insert(db, tg_id=8002, user_id=OTHER,
                                    text="ещё", age_s=10)
        hidden_id = await _insert(db, tg_id=8003, user_id=OTHER,
                                  text="вне окна", age_s=10)
        deleted_id = await _insert(db, tg_id=8004, user_id=OTHER,
                                   text="удалено", age_s=10,
                                   message_state="deleted")
        unavailable_id = await _insert(db, tg_id=8005, user_id=OTHER,
                                       text="недоступно", age_s=10,
                                       message_state="unavailable")
        stale_id = await _insert(db, tg_id=8006, user_id=OTHER,
                                 text="старое", age_s=10 * 86400)
        cur_tg = 8000
        msg = _live_message(tg_id=cur_tg, user_id=USER)
        window = [
            {"id": visible_id, "tg_message_id": 8001, "user_id": OTHER,
             "text": "видимое", "timestamp": int(time.time()) - 10,
             "media_type": "text", "reply_to_id": None},
            {"id": visible_id2, "tg_message_id": 8002, "user_id": OTHER,
             "text": "ещё", "timestamp": int(time.time()) - 10,
             "media_type": "text", "reply_to_id": None},
        ]
        refs = await tmrefs.build_turn_message_refs(db, CHAT, msg,
                                                    window=window)

        async def _res(**over):
            return await cdd.resolve_delivery(
                _plan(**over), refs, db=db, chat_id=CHAT,
                mode="reply", require_visible=True)

        # explicit chat: no binding even if target present
        r = await _res(delivery="chat", target_message_id=visible_id,
                       target_user_id=OTHER)
        assert r.is_explicit_chat and r.reply_to_tg_id is None
        # explicit valid reply
        r = await _res(delivery="reply", target_message_id=visible_id,
                       target_user_id=OTHER)
        assert r.is_resolved_reply and r.target_tg_id == 8001
        # missing/invalid: effective plain, no binding
        r = await _res(delivery=None, target_message_id=visible_id)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reply_to_tg_id is None and r.is_unresolved
        r = await _res(delivery="telepathy", target_message_id=visible_id)
        assert r.effective_form == cdd.FORM_PLAIN and r.is_unresolved
        # reply target not in visible context
        r = await _res(delivery="reply", target_message_id=hidden_id)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reason == cdd.R_TARGET_NOT_IN_CONTEXT
        assert r.reply_to_tg_id is None
        # deleted / unavailable
        r = await _res(delivery="reply", target_message_id=deleted_id)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reason in (cdd.R_TARGET_DELETED, cdd.R_TARGET_UNAVAILABLE)
        r = await _res(delivery="reply", target_message_id=unavailable_id)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reason in (cdd.R_TARGET_DELETED, cdd.R_TARGET_UNAVAILABLE)
        # stale non-anchor (even if visible row passed)
        refs_stale = await tmrefs.build_turn_message_refs(
            db, CHAT, msg,
            window=[{"id": stale_id, "tg_message_id": 8006,
                     "user_id": OTHER, "text": "старое",
                     "timestamp": int(time.time()) - 10 * 86400,
                     "media_type": "text", "reply_to_id": None}])
        r = await cdd.resolve_delivery(
            _plan(delivery="reply", target_message_id=stale_id),
            refs_stale, db=db, chat_id=CHAT, require_visible=True)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reason == cdd.R_TARGET_STALE
        # addressee/target author contradiction
        r = await _res(delivery="reply", target_message_id=visible_id,
                       target_user_id=USER)
        assert r.effective_form == cdd.FORM_PLAIN
        assert r.reason == cdd.R_TARGET_ADDRESSEE_MISMATCH
        # never reassigns to the trigger or another visible row
        assert r.target_tg_id is None and r.reply_to_tg_id is None
        # legacy stays labelled legacy
        legacy = await cdd.resolve_delivery(
            l1.fallback_plan("q"), refs, db=db, chat_id=CHAT,
            mode="reply", require_visible=True)
        assert legacy.decision == cdd.DEC_LEGACY
        assert legacy.effective_form == cdd.FORM_LEGACY
        assert legacy.reply_to_tg_id == cur_tg
    finally:
        await db.close()


# ── 4. real Direct turn: missing delivery repair once / unresolved plain ───

class _ScriptLLM:
    def __init__(self, l1_texts, l2="ok"):
        self.l1_texts = list(l1_texts)
        self.l2 = l2
        self.calls = []
        self.l1_messages = []
        self.l2_messages = []

    async def generate(self, messages, *, step=None, **kwargs):
        self.calls.append(step)
        if step == "l1_planner":
            self.l1_messages.append([dict(m) for m in messages])
            return self.l1_texts.pop(0) if self.l1_texts else self.l1_texts
        if step == "l2_writer":
            self.l2_messages.append([dict(m) for m in messages])
        return self.l2


class _Bot:
    id = 42

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append({"chat_id": chat_id, "text": text, **kwargs})
        return SimpleNamespace(message_id=9000 + len(self.sent))

    async def send_chat_action(self, *a, **k):
        return True


class _Memory:
    def __init__(self, rows):
        self.rows = list(rows)

    async def get_window_messages(self, chat_id):
        return list(self.rows)

    async def get_rag_context(self, *a, **k):
        return ""

    async def get_rag_facts(self, *a, **k):
        return []

    async def retrieve_fact_candidates(self, *a, **k):
        return []

    async def rerank_rag_facts(self, query, facts):
        return list(facts)

    async def memorize_facts(self, *a, **k):
        return None

    async def memorize_self_reply(self, *a, **k):
        return 1


async def _run_direct(tmp_path, monkeypatch, *, l1_texts, answer="ответ",
                      reply=None, tg_id=9001, user_id=USER,
                      mem_rows=None, db=None, bot=None, patch_build=True):
    from config.settings import Settings
    from tests.test_direct_chat import _make_service
    monkeypatch.setattr(Settings, "DIRECT_L1_ENABLED", True)
    monkeypatch.setattr(Settings, "DIRECT_DECISION_MAKING_ENABLED", True)
    monkeypatch.setattr(Settings, "PERSONA_ENABLED", False)
    own = db is None
    db = db or await _db(tmp_path, "direct.db")
    llm = _ScriptLLM(l1_texts, l2=answer)
    svc = _make_service(memory=_Memory(mem_rows or []), db=db, llm=llm)
    if patch_build:
        svc._build_user_content = AsyncMock(return_value=[])
    svc._image_pre_gate_block = AsyncMock(return_value=None)
    svc._dig_pre_gate_block = AsyncMock(return_value=None)
    bot = bot or _Bot()
    msg = _live_message(tg_id=tg_id, user_id=user_id, text="бот, ответь",
                        reply=reply)
    await svc.handle(bot, msg, SimpleNamespace(id=user_id))
    if own:
        await db.close()
    return svc, bot, db, msg, llm


@pytest.mark.asyncio
async def test_missing_delivery_targeted_triggers_one_existing_repair(
        tmp_path, monkeypatch):
    import json
    db = await _db(tmp_path, "repair.db")
    try:
        target_id = await _insert(db, tg_id=8101, user_id=OTHER,
                                  text="чужая реплика")
        cur_id = await _insert(db, tg_id=8100, user_id=USER, text="вопрос")
        cur = await db.db.execute(
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, "
            "media_type, author_name, tg_message_id FROM smart_messages "
            "WHERE chat_id=? ORDER BY timestamp", (CHAT,))
        rows = [dict(r) for r in await cur.fetchall()]
        missing = json.dumps({"action": "reply", "response_act": "answer",
                              "extent": "auto", "confidence": 0.9,
                              "target_message_id": target_id,
                              "target_user_id": OTHER}, ensure_ascii=False)
        fixed = json.dumps({"action": "reply", "response_act": "answer",
                            "extent": "auto", "confidence": 0.9,
                            "delivery": "reply",
                            "target_message_id": target_id,
                            "target_user_id": OTHER}, ensure_ascii=False)
        svc, bot, _db2, msg, llm = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[missing, fixed],
            db=db, mem_rows=rows, tg_id=8100)
        assert [c for c in llm.calls if c == "l1_planner"] == [
            "l1_planner", "l1_planner"]  # initial + one existing repair
        assert "delivery" in str(llm.l1_messages[-1][-1]["content"])
        assert "target_message_id" in str(llm.l1_messages[-1][-1]["content"])
        assert bot.sent and bot.sent[0].get("reply_to_message_id") == 8101
        assert msg.message_id == 8100
        # ledger parent is actual applied Telegram reply, not causal trigger
        cur = await db.db.execute(
            "SELECT parent_message_ref FROM mca_bot_outputs "
            "WHERE chat_id=? ORDER BY rowid DESC LIMIT 1", (CHAT,))
        row = await cur.fetchone()
        assert row is not None and row[0] == "tg:8101"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unresolved_after_repair_is_plain_not_intentional_chat(
        tmp_path, monkeypatch):
    import json
    db = await _db(tmp_path, "unresolved.db")
    try:
        target_id = await _insert(db, tg_id=8111, user_id=OTHER,
                                  text="чужая")
        await _insert(db, tg_id=8110, user_id=USER, text="вопрос")
        missing = json.dumps({"action": "reply", "response_act": "answer",
                              "extent": "auto", "confidence": 0.9,
                              "target_message_id": target_id})
        svc, bot, _db2, msg, llm = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[missing, missing], db=db,
            mem_rows=[{"id": 8110, "tg_message_id": 8110, "user_id": USER,
                       "text": "вопрос", "timestamp": int(time.time()) - 5,
                       "media_type": "text", "reply_to_id": None},
                      {"id": target_id, "tg_message_id": 8111,
                       "user_id": OTHER, "text": "чужая",
                       "timestamp": int(time.time()) - 4,
                       "media_type": "text", "reply_to_id": None}])
        assert [c for c in llm.calls if c == "l1_planner"] == [
            "l1_planner", "l1_planner"]
        assert bot.sent and "reply_to_message_id" not in bot.sent[0]
        assert bot.sent[0].get("reply_to_message_id") != msg.message_id
        # Writer gets effective plain + reason, not an intentional chat form.
        assert llm.l2_messages, "Writer was not called"
        l2_text = "".join(str(m.get("content"))
                          for m in llm.l2_messages[-1])
        assert "обычное сообщение без reply-привязки" in l2_text
        assert "delivery_missing_or_invalid" in l2_text
        assert "явный выбор L1" not in l2_text
        assert "Telegram-reply на сообщение" not in l2_text
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_simple_dialogue_missing_delivery_no_extra_call_plain(
        tmp_path, monkeypatch):
    import json
    db = await _db(tmp_path, "simple.db")
    try:
        await _insert(db, tg_id=8120, user_id=USER, text="вопрос")
        simple = json.dumps({"action": "reply", "response_act": "answer",
                             "extent": "auto", "confidence": 0.9})
        svc, bot, _db2, msg, llm = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[simple], db=db, tg_id=8120)
        assert [c for c in llm.calls if c == "l1_planner"] == [
            "l1_planner"]
        assert bot.sent and "reply_to_message_id" not in bot.sent[0]
        assert bot.sent[0].get("reply_to_message_id") != msg.message_id
        l2_text = "".join(str(m.get("content"))
                          for m in llm.l2_messages[-1])
        assert "обычное сообщение без reply-привязки" in l2_text
        assert "delivery_missing_or_invalid" in l2_text
        assert "явный выбор L1" not in l2_text
        assert "Telegram-reply на сообщение" not in l2_text
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_explicit_chat_with_target_stays_chat_without_repair(
        tmp_path, monkeypatch):
    import json
    db = await _db(tmp_path, "chat.db")
    try:
        target_id = await _insert(db, tg_id=8130, user_id=OTHER,
                                  text="чужая")
        await _insert(db, tg_id=8131, user_id=USER, text="вопрос")
        chat = json.dumps({"action": "reply", "response_act": "answer",
                           "extent": "auto", "confidence": 0.9,
                           "delivery": "chat",
                           "target_message_id": target_id,
                           "target_user_id": OTHER})
        svc, bot, _db2, msg, llm = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[chat], db=db, tg_id=8131)
        assert [c for c in llm.calls if c == "l1_planner"] == [
            "l1_planner"]
        assert bot.sent and "reply_to_message_id" not in bot.sent[0]
        l2_text = "".join(str(m.get("content"))
                          for m in llm.l2_messages[-1])
        assert "явный выбор L1" in l2_text
        assert "delivery_missing_or_invalid" not in l2_text
    finally:
        await db.close()


# ── 5. receipts: no false parent links in existing stores ───────────────────

@pytest.mark.asyncio
async def test_receipt_stripped_reply_writes_no_false_parent(tmp_path):
    db = await _db(tmp_path, "recv1.db")
    try:
        attempts = []

        class GoneBot:
            async def send_message(self, chat_id, text, **kwargs):
                attempts.append(dict(kwargs))
                if kwargs.get("reply_to_message_id"):
                    raise TelegramBadRequest(
                        method="sendMessage",
                        message="Bad Request: message to be replied not found")
                return SimpleNamespace(message_id=1234)

        receipt = odl.new_receipt(requested_reply_to=77)
        sent_id = await dcs.DirectChatService._send_direct_answer(
            GoneBot(), CHAT, "ответ", 77, receipt=receipt)
        assert sent_id == 1234
        assert attempts[0]["reply_to_message_id"] == 77
        assert "reply_to_message_id" not in attempts[1]
        assert receipt.reply_applied is False
        assert receipt.reply_parent_tg_id is None
        assert receipt.reason == "target_gone"
        assert odl.actual_reply_parent(receipt) is None
        assert odl.ledger_parent_ref(receipt) is None
        await odl.persist_bot_reply_links(db, CHAT, 1234, "ответ", receipt)
        assert await db.get_bot_reply_parent(CHAT, 1234, time.time()) is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_receipt_applied_reply_and_rich_no_false_parent(tmp_path):
    db = await _db(tmp_path, "recv2.db")
    try:
        class OkBot:
            async def send_message(self, chat_id, text, **kwargs):
                return SimpleNamespace(
                    message_id=2001,
                    reply_to_message=SimpleNamespace(
                        message_id=kwargs.get("reply_to_message_id")))

        receipt = odl.new_receipt(requested_reply_to=88)
        await dcs.DirectChatService._send_direct_answer(
            OkBot(), CHAT, "ответ", 88, receipt=receipt)
        assert receipt.reply_applied is True
        assert receipt.reply_parent_tg_id == 88
        await odl.persist_bot_reply_links(db, CHAT, 2001, "ответ", receipt)
        assert await db.get_bot_reply_parent(CHAT, 2001, time.time()) == 88
        assert odl.ledger_parent_ref(receipt) == "tg:88"

        class RichBot:
            async def send_rich_message(self, chat_id, rich, **kwargs):
                return SimpleNamespace(message_id=2002)

        receipt2 = odl.new_receipt(requested_reply_to=99)
        sent2 = await dcs.DirectChatService._send_direct_answer(
            RichBot(), CHAT, "ответ", 99, rich=True, receipt=receipt2)
        assert sent2 == 2002
        assert receipt2.reply_applied is False
        assert receipt2.reply_parent_tg_id is None
        assert receipt2.reason == "rich_no_reply"
        assert odl.ledger_parent_ref(receipt2) is None
        await odl.persist_bot_reply_links(db, CHAT, 2002, "ответ", receipt2)
        assert await db.get_bot_reply_parent(CHAT, 2002, time.time()) is None
    finally:
        await db.close()


# ── 6. Writer plan block and trace chain ────────────────────────────────────

def test_writer_plan_block_resolved_delivery_forms():
    from services import canonical_context as cc
    proj = cc.SpeechProjection(run_id="r1")
    msg_label = proj.message_label("tg:777")
    resolved_reply = cdd.ResolvedDelivery(
        decision=cdd.DEC_EXPLICIT_REPLY, source="llm",
        status=cdd.ST_RESOLVED, effective_form=cdd.FORM_REPLY,
        target_row_id=55, target_tg_id=777,
        semantic_addressee_user_id=OTHER)
    plan = _plan(delivery="reply", target_message_id=55,
                 target_user_id=OTHER)
    block = l1.build_l2_plan_block(
        plan, include_delivery=True, resolved_delivery=resolved_reply,
        projection=proj, label_of=lambda rid: msg_label,
        name_of=lambda uid: "Петя")
    assert "Telegram-reply на сообщение" in block
    assert msg_label in block
    assert "смысловой адресат: Петя (U" in block

    resolved_plain = cdd.ResolvedDelivery(
        decision=cdd.DEC_UNRESOLVED, source="llm",
        status=cdd.ST_UNRESOLVED, reason=cdd.R_DELIVERY_UNRESOLVED,
        effective_form=cdd.FORM_PLAIN,
        semantic_addressee_user_id=OTHER)
    block_plain = l1.build_l2_plan_block(
        plan, include_delivery=True, resolved_delivery=resolved_plain,
        projection=proj, label_of=lambda rid: msg_label,
        name_of=lambda uid: "Петя")
    assert "обычное сообщение без reply-привязки" in block_plain
    assert "delivery_missing_or_invalid" in block_plain
    assert "Telegram-reply на сообщение" not in block_plain
    assert "не утверждай, что это Telegram-reply" in block_plain
    # explicit chat stays distinct from unresolved plain
    resolved_chat = cdd.ResolvedDelivery(
        decision=cdd.DEC_EXPLICIT_CHAT, source="llm",
        status=cdd.ST_RESOLVED, effective_form=cdd.FORM_CHAT,
        semantic_addressee_user_id=OTHER)
    block_chat = l1.build_l2_plan_block(
        plan, include_delivery=True, resolved_delivery=resolved_chat,
        projection=proj, label_of=lambda rid: msg_label,
        name_of=lambda uid: "Петя")
    assert "явный выбор L1" in block_chat
    assert "delivery_missing_or_invalid" not in block_chat
    # legacy explicitly labelled, not model choice
    resolved_legacy = cdd.ResolvedDelivery(
        decision=cdd.DEC_LEGACY, source="fallback",
        status=cdd.ST_LEGACY, effective_form=cdd.FORM_LEGACY)
    block_legacy = l1.build_l2_plan_block(
        plan, include_delivery=True, resolved_delivery=resolved_legacy)
    assert "legacy-режим" in block_legacy


def test_trace_keeps_chain_and_actual_delivery_not_false_reply():
    cid = "trace-social-362"
    ttrace.reset()
    try:
        refs = tmrefs.TurnMessageRefs(
            chat_id=CHAT,
            current=tmrefs.TurnMessageRef(
                source_kind=tmrefs.SOURCE_CURRENT, tg_message_id=7001,
                row_id=11, author_user_id=USER, alias="Вася", text="q"),
            reply_parent=tmrefs.TurnMessageRef(
                source_kind=tmrefs.SOURCE_REPLY_PARENT, tg_message_id=7000,
                row_id=10, author_user_id=OTHER, alias="Петя", text="p"),
        )
        resolved = cdd.ResolvedDelivery(
            decision=cdd.DEC_EXPLICIT_REPLY, source="llm",
            requested_delivery="reply", requested_target_row_id=10,
            requested_addressee_user_id=OTHER,
            status=cdd.ST_RESOLVED, effective_form=cdd.FORM_REPLY,
            target_row_id=10, target_tg_id=7000,
            target_author_user_id=OTHER,
            semantic_addressee_user_id=OTHER)
        ttrace.begin(cid, chat_id=CHAT, trigger="direct",
                     source_message_id=7001, source_author_id=USER,
                     reply_to_message_id=7000, reply_to_author_id=OTHER)
        ttrace.note_social_context(cid, refs=refs, resolution=resolved)
        receipt = odl.new_receipt(channel="plain", requested_reply_to=7000)
        receipt.sent_ids.append(9001)
        odl.mark_reply_not_applied(receipt, "target_gone")
        ttrace.note_delivery(
            cid, outcome="success", tg_message_ids=[9001], channel="plain",
            receipt=receipt, delivery_resolution=resolved)
        trace = ttrace.get(cid)
        assert trace is not None
        ctx = trace.context_payload()
        assert ctx["social"]["incoming_message_id"] == 7001
        assert ctx["social"]["incoming_author_id"] == USER
        assert ctx["social"]["reply_parent_tg_id"] == 7000
        assert ctx["social"]["reply_parent_author_id"] == OTHER
        assert ctx["social"]["semantic_addressee_user_id"] == OTHER
        assert ctx["social"]["effective_form"] == "reply"
        dl = trace.delivery_payload()["delivery"]
        assert dl["actual_delivery_form"] == "chat"
        assert dl["reply_applied"] is False
        assert dl["reply_parent_tg_id"] is None
        assert dl["effective_form"] == "reply"
        assert dl["actual_delivery_form"] == "chat"
        assert dl["delivery_mismatch"] == "target_gone"
        assert trace.delivery_payload()["social"]["incoming_message_id"] == 7001
    finally:
        ttrace.reset()


# ── 7. tool/free-task/material-author target separation ─────────────────────

def test_tool_and_material_targets_are_not_speech_addressee():
    # current_state requires explicit capability_arguments, not target_user_id
    plan = l1.L1Plan(capabilities_needed=("current_state",),
                     target_user_id=34)
    steps, _ = dx.derive_simple_steps(
        plan, query="он в муте?", announced={"get_current_state"})
    assert steps[0]["arguments"] == {"scope": "all"}
    plan_explicit = l1.L1Plan(
        capabilities_needed=("current_state",), target_user_id=99,
        capability_arguments={"get_current_state": {"user_id": 34}})
    steps2, _ = dx.derive_simple_steps(
        plan_explicit, query="он в муте?",
        announced={"get_current_state"})
    assert steps2[0]["arguments"] == {"scope": "all", "user_id": 34}

    # resolve_participants fallback never uses speech target_user_id
    args, err = dx._fallback_capability_arguments(
        cap="participants", tool="resolve_participants",
        plan=l1.L1Plan(target_user_id=34), q="кто такой Вася?", urls=[],
        ctx=SimpleNamespace(), steps=[])
    assert args == {} and err == "needs_model_arguments"

    # material author is a typed field, not the speech addressee
    material_plan = l1.normalize_l1_plan({
        "action": "reply", "delivery": "chat",
        "capabilities_needed": ["chat_memory"],
        "target_user_id": USER, "material_author_user_id": OTHER})
    assert material_plan.material_author_user_id == OTHER
    assert dcs._plan_material_author(material_plan) == OTHER
    speech_only = l1.normalize_l1_plan({
        "action": "reply", "delivery": "chat",
        "capabilities_needed": ["chat_memory"], "target_user_id": USER})
    assert dcs._plan_material_author(speech_only) is None

    # free task has its own typed targets
    ft_plan = l1.normalize_l1_plan({
        "action": "reply", "delivery": "chat", "target_user_id": USER,
        "target_message_id": 55,
        "free_task": {"needed": True, "kind": "addressed",
                      "text": "напомни", "target_message_id": 77,
                      "target_user_id": OTHER}})
    assert ft_plan.free_task is not None
    assert ft_plan.free_task.target_message_id == 77
    assert ft_plan.free_task.target_user_id == OTHER
    assert ft_plan.target_user_id == USER and ft_plan.target_message_id == 55
