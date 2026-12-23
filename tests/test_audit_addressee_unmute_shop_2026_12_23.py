"""Owner P0 full edition 23.12.2026 (§§2-6) acceptance probes.

Exercises the real resolver, intake, vote store, panel store/delivery and
rendered web helpers with isolated storage and a recording transport.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import addressee_resolution as addrs
from services import shop_moderation_intent as mi
from services import shop_window_delivery as wd
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_NO_ACTION,
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from services.shop_panel_store import SQLitePanelDraftStore, WindowLink
from services.shop_votes import (
    KIND_MODERATION,
    VOTE_EXECUTED,
    VOTE_OPEN,
    VOTE_REJECTED,
    ShopVoteStore,
    VoteRecord,
)
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    NOW,
    _close as _close_stack,
    _catalog,
    _stack as _intake_stack,
)
from tests.test_shop_private_windows_2026_12_23 import (
    _DirectoryDb,
    _dir_rows,
)

TARGET = 5005
OTHER = 5006


class _CompleteDb(_DirectoryDb):
    async def get_tg_chat_sync_state(self, chat_id):
        return {"completeness": "full", "known_count": len(self.rows),
                "telegram_count": len(self.rows), "last_sync_at": 100,
                "reason": "", "retry_after_at": 0}


def _complete_db(rows):
    return _CompleteDb(rows)


def _person_row(uid, first, last="", username=""):
    return (uid, first, last, username)


class _StateBot:
    """Recording bot with explicit per-user moderation state."""

    id = 4242

    def __init__(self, *, states=None, users=None, fail_member=False,
                 admin=True):
        self.states = dict(states or {})
        self.users = dict(users or {})
        self.fail_member = fail_member
        self.admin = admin
        self.restrict_calls = []
        self.unban_calls = []
        self.invoices = []
        self.messages = []

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               title="Тестовая", permissions=None)

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if self.fail_member:
            raise RuntimeError("Telegram unavailable")
        if uid == self.id:
            return SimpleNamespace(
                status="administrator", is_member=True,
                user=SimpleNamespace(id=uid, is_bot=True),
                can_restrict_members=True, can_delete_messages=True,
                can_send_polls=True, can_pin_messages=True,
                can_manage_chat=True)
        spec = self.states.get(uid, {"status": "member"})
        status = spec.get("status", "member")
        perms = spec.get("permissions")
        user = self.users.get(uid) or SimpleNamespace(
            id=uid, is_bot=False, username=f"u{uid}", first_name=f"У{uid}",
            last_name="")
        return SimpleNamespace(
            status=status,
            is_member=bool(spec.get("is_member", status not in ("left", "kicked"))),
            permissions=perms,
            until_date=spec.get("until_date"),
            user=user)

    async def get_chat_administrators(self, chat_id):
        return []

    async def get_chat_member_count(self, chat_id):
        return 5

    async def restrict_chat_member(self, **kwargs):
        self.restrict_calls.append(dict(kwargs))
        return True

    async def ban_chat_member(self, **kwargs):
        self.restrict_calls.append(dict(kwargs))
        return True

    async def unban_chat_member(self, **kwargs):
        self.unban_calls.append(dict(kwargs))
        return True

    async def send_invoice(self, **kwargs):
        self.invoices.append(dict(kwargs))
        return SimpleNamespace(message_id=1)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(dict(kwargs))
        return "https://t.me/invoice/test"


def _make_stack(tmp_path, *, payload, rows, bot=None, states=None,
                users=None):
    db = _complete_db(rows)
    bot = bot or _StateBot(states=states)
    if users is None:
        users = {}
        for row in rows:
            uid = int(row["user_id"])
            users[uid] = SimpleNamespace(
                id=uid, is_bot=False,
                username=str(row.get("username") or f"u{uid}"),
                first_name=str(row.get("first_name") or ""),
                last_name=str(row.get("last_name") or ""))
    for uid, user in users.items():
        bot.users.setdefault(int(uid), user)
    stack = _intake_stack(
        tmp_path, db=db, bot=bot, llm_payload=json.dumps(payload))
    return stack


def _add_vote(store, *, vote_id, chat_id=CHAT, target=TARGET,
              capability="mute", state=VOTE_REJECTED, result=None,
              failure_reason="vote_not_passed", created=1, updated=2,
              thread_id=None):
    intent = {"capability": capability, "target_user_id": target}
    if thread_id is not None:
        intent["thread_id"] = thread_id
    store.create(VoteRecord(
        vote_id=vote_id, kind=KIND_MODERATION, order_id="order-" + vote_id,
        grant_id="grant-" + vote_id, chat_id=int(chat_id),
        scope_key="chat", buyer_user_id=BUYER, revision=1, state=state,
        intent=intent, question="", description="", proposal_text="",
        closes_at=0, created_at=int(created), updated_at=int(updated),
        result=dict(result or {}), failure_reason=failure_reason))


# ---------------------------------------------------------------------------
# §3 canonical addressee selection
# ---------------------------------------------------------------------------
def _roster(*candidates):
    return addrs.AddresseeRoster(tuple(candidates), identity_complete=True)


def _cand(ref, uid, name="", username="", aliases=(), status="member"):
    return addrs.AddresseeCandidate(
        ref=ref, user_id=uid, name=name, username=username,
        aliases=tuple(aliases), membership_status=status)


def test_shared_fields_distributed_across_ids_and_exact_login():
    roster = _roster(
        _cand("p1", 1, aliases=("Кварц",)),
        _cand("p2", 2, name="Кварц"),
        _cand("p3", 3, username="Kvarcz_789"),
    )
    for query in ("Кварц", "Кварцу", "кварц"):
        ids = {m.user_id for m in addrs.match_roster(roster, query)}
        assert ids == {1, 2, 3}
    explicit = addrs.match_roster(roster, "@Kvarcz_789")
    assert {m.user_id for m in explicit} == {3}
    assert explicit[0].exact is True
    # One ID carrying many matching fields is still one person.
    same = _roster(_cand("p1", 1, name="Вереск", username="veresk_1",
                         aliases=("Вереск", "верес")))
    assert {m.user_id for m in addrs.match_roster(same, "Вереск")} == {1}


def test_script_morphology_compound_login_and_no_substring_choice():
    roster = _roster(
        _cand("p1", 10, name="Сергей"),
        _cand("p2", 11, name="Sergey"),
        _cand("p3", 12, username="RedFox_77"),
        _cand("p4", 13, username="Malina_3"),
    )
    assert {m.user_id for m in addrs.match_roster(roster, "Сергею")} >= {10}
    # Cyrillic <-> Latin both directions through one library step.
    assert {m.user_id for m in addrs.match_roster(roster, "Sergey")} == {10, 11}
    assert {m.user_id for m in addrs.match_roster(roster, "Сергей")} == {10, 11}
    assert {m.user_id for m in addrs.match_roster(roster, "RedFox")} == {12}
    assert {m.user_id for m in addrs.match_roster(roster, "Fox")} == {12}
    # Arbitrary substring in another word never selects.
    assert addrs.match_roster(roster, "Alina") == ()
    # Prefix suggestion is not selection (marked prefix, not exact).
    prefix = addrs.match_roster(roster, "RedF", allow_prefix=True)
    assert prefix and prefix[0].prefix is True


@pytest.mark.asyncio
async def test_model_ref_order_activity_and_shortlist_do_not_change_decision(
        tmp_path):
    rows = _dir_rows(_person_row(101, "Мирослав", "Верес", "m_veres"),
                     _person_row(102, "Мирослав", "Кром", "m_krom"),
                     _person_row(103, "Ясна", "", "yasna_9"))
    roster = await addrs.build_roster(
        chat_id=CHAT, db=_complete_db(rows), full_identity=True)
    assert roster.identity_complete is True
    fixed = dict(capability="mute", duration_seconds=3600,
                 target_mention="Мирославу", target_fragment="Мирославу",
                 reason="спам")
    outcomes = []
    for ref, refs in (("", ()), ("p1", ()), ("p2", ()),
                      ("p1", ("p1", "p2"))):
        parsed = mi.ParsedIntent(target_ref=ref, target_refs=refs, **fixed)
        resolved = await mi.resolve_explicit_target(
            parsed, roster=roster, chat_id=CHAT,
            db=_complete_db(rows), bot=_StateBot(), text="Мут Мирославу")
        outcomes.append((resolved.target_resolution,
                         resolved.target_user_id,
                         tuple(sorted(r[0] for r in resolved.target_candidates))))
    assert len(set(outcomes)) == 1
    assert outcomes[0][0] == "ambiguous"
    assert outcomes[0][2] == (101, 102)

    # Adding a new matching ID makes a formerly unique exact name ambiguous.
    unique_rows = _dir_rows(_person_row(110, "Златослав", "", "zlat"))
    unique_roster = await addrs.build_roster(
        chat_id=CHAT, db=_complete_db(unique_rows), full_identity=True)
    parsed = mi.ParsedIntent(capability="mute", duration_seconds=3600,
                             target_mention="Златослав",
                             target_fragment="Златослав")
    one = await mi.resolve_explicit_target(
        parsed, roster=unique_roster, chat_id=CHAT,
        db=_complete_db(unique_rows), bot=_StateBot(), text="Мут Златослав")
    assert one.target_user_id == 110
    assert one.target_resolution == "resolved"
    added_rows = _dir_rows(_person_row(110, "Златослав", "", "zlat"),
                           _person_row(111, "Златослав", "Тень", "ten"))
    added_roster = await addrs.build_roster(
        chat_id=CHAT, db=_complete_db(added_rows), full_identity=True)
    two = await mi.resolve_explicit_target(
        parsed, roster=added_roster, chat_id=CHAT,
        db=_complete_db(added_rows), bot=_StateBot(), text="Мут Златослав")
    assert two.target_resolution == "ambiguous"
    assert {r[0] for r in two.target_candidates} == {110, 111}
    # Adding a field to the existing ID does not change the unique result.
    field_rows = _dir_rows(_person_row(110, "Златослав", "", "zlat"),
                           _person_row(112, "Иной", "Узор", "uzor"))
    field_roster = await addrs.build_roster(
        chat_id=CHAT, db=_complete_db(field_rows), full_identity=True)
    still = await mi.resolve_explicit_target(
        parsed, roster=field_roster, chat_id=CHAT,
        db=_complete_db(field_rows), bot=_StateBot(), text="Мут Златослав")
    assert still.target_user_id == 110 and still.target_resolution == "resolved"


@pytest.mark.asyncio
async def test_incomplete_and_stale_directory_never_auto_selects_name(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "tihiy"))
    # State says full/counts equal but the completed timestamp is missing.
    db_missing = _complete_db(rows)

    class _MissingComplete:
        async def list_tg_identity_chat_rows(self, chat_id, limit=None):
            return await db_missing.list_tg_identity_chat_rows(chat_id, limit)
        async def get_users_meta(self, chat_id, user_ids=None, limit=None):
            return []
        async def get_tg_chat_sync_state(self, chat_id):
            return {"completeness": "full", "known_count": 1,
                    "telegram_count": 1}

    roster = await addrs.build_roster(
        chat_id=CHAT, db=_MissingComplete(), full_identity=True)
    assert roster.identity_complete is False
    assert "sync_not_completed" in roster.identity_reason
    # Count mismatch despite full flag.
    class _CountMismatch(_DirectoryDb):
        async def get_tg_chat_sync_state(self, chat_id):
            return {"completeness": "full", "known_count": 2,
                    "telegram_count": 2, "last_sync_at": 5, "reason": ""}
    roster2 = await addrs.build_roster(
        chat_id=CHAT, db=_CountMismatch(rows), full_identity=True)
    assert roster2.identity_complete is False
    # A unique visible name under an incomplete roster needs confirmation.
    parsed = mi.ParsedIntent(capability="mute", duration_seconds=3600,
                             target_mention="Тихий",
                             target_fragment="Тихий")
    out = await mi.resolve_explicit_target(
        parsed, roster=roster, chat_id=CHAT, db=_MissingComplete(),
        bot=_StateBot(), text="Мут Тихий")
    assert out.target_resolution == "ambiguous"
    assert out.target_candidates
    # Exact @username works despite the incomplete roster.
    db = _complete_db(rows)
    bot = _StateBot(users={TARGET: SimpleNamespace(
        id=TARGET, is_bot=False, username="tihiy", first_name="Тихий",
        last_name="")})
    stack = _intake_stack(
        tmp_path, db=db, bot=bot,
        llm_payload=json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_username": "tihiy", "needs_clarification": False,
            "action_named": True}))
    try:
        ok = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @tihiy на час", reply=None)
        assert ok.status == STATUS_PREVIEW, ok
        assert ok.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_model_invented_surname_and_username_stay_out(tmp_path):
    rows = _dir_rows(_person_row(201, "Павел", "Свет", "pavel_s"),
                     _person_row(202, "Павел", "Котов", "kotov_p"))
    db = _complete_db(rows)
    # Model adds a surname that is absent from the user's fragment.
    stack = _intake_stack(
        tmp_path / "surname", db=db, bot=_StateBot(),
        llm_payload=json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_mention": "Павел Свет", "target_fragment": "Павлу",
            "needs_clarification": False, "action_named": True}))
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут Павлу на час", reply=None)
        assert out.status == STATUS_CLARIFICATION
        assert {item["id"] for item in out.preview["target_options"]} == {
            "201", "202"}
    finally:
        _close_stack(stack)
    # Model invents @username not present in the message; rejected.
    stack2 = _intake_stack(
        tmp_path / "handle", db=db, bot=_StateBot(),
        llm_payload=json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_username": "kotov_p", "needs_clarification": False,
            "action_named": True}))
    try:
        out2 = await stack2.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут Павлу на час", reply=None)
        assert out2.status == STATUS_CLARIFICATION
    finally:
        _close_stack(stack2)
    # Reason username is not the target.
    stack3 = _intake_stack(
        tmp_path / "reason", db=db, bot=_StateBot(),
        llm_payload=json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_mention": "Павел Свет", "target_fragment": "Павла",
            "reason": "за оскорбление @kotov_p", "needs_clarification": False,
            "action_named": True}))
    try:
        out3 = await stack3.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Замуть Павла за оскорбление @kotov_p на час", reply=None)
        # Only the anchored target fragment is searched; the reason handle is
        # not substituted as target.
        assert out3.status == STATUS_CLARIFICATION
        assert not (out3.preview or {}).get("intent")
    finally:
        _close_stack(stack3)


# ---------------------------------------------------------------------------
# §4 unmute truth
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_unmute_without_mute_reports_vote_history_no_action(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: {"status": "member"}},
        payload={"capability": "unmute",
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    try:
        _add_vote(stack.vote_store, vote_id="rejected-majority",
                  result={"approved": False, "yes": 1, "no": 7,
                          "tally_verified": True, "reason": "vote_not_passed"})
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @quiet_target", reply=None)
        assert out.status == STATUS_NO_ACTION, out
        assert out.reason == "no_active_mute"
        assert "нет мута" in out.text.lower()
        assert "большинство проголосовало против" in out.text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        # No new vote row was created.
        assert len(stack.vote_store.target_votes(CHAT, TARGET)) == 1
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("state,expected", [
    ({"status": "restricted", "is_member": True,
      "permissions": SimpleNamespace(can_send_messages=True,
                                     can_send_photos=False)},
     "фото"),
    ({"status": "restricted", "is_member": True,
      "permissions": SimpleNamespace(can_send_photos=True)}, None),
])
async def test_unmute_media_only_and_unknown_field_truth(tmp_path, state,
                                                         expected):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: state},
        payload={"capability": "unmute",
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @quiet_target", reply=None)
        if expected is None:
            # Missing can_send_messages on a restricted member is unverified,
            # not proof of "no mute".
            assert out.status == STATUS_UNAVAILABLE, out
            assert out.retryable is True
            assert out.reason == "permissions_unverified"
        else:
            assert out.status == STATUS_NO_ACTION, out
            assert expected in out.text
            assert "нет мута" in out.text.lower() or "мута на сообщения нет" in out.text.lower()
            assert stack.bot.restrict_calls == []
            assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_unmute_read_error_is_retry_not_no_mute(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    bot = _StateBot(fail_member=True)
    stack = _make_stack(
        tmp_path, rows=rows, bot=bot,
        payload={"capability": "unmute",
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @quiet_target", reply=None)
        assert out.status == STATUS_UNAVAILABLE, out
        assert out.retryable is True
        assert out.status != STATUS_NO_ACTION
        assert out.reason in ("target_unavailable", "target_source_unavailable",
                              "membership_unverified")
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("vote_state,result,expect_majority", [
    (VOTE_REJECTED, {"approved": False, "yes": 3, "no": 3,
                     "reason": "tie"}, False),
    (VOTE_REJECTED, {"approved": False, "yes": 0, "no": 0,
                     "reason": "no_votes"}, False),
    (VOTE_REJECTED, {"approved": False, "yes": 1, "no": 7,
                     "tally_verified": False, "reason": "vote_not_passed"},
     False),
    (VOTE_OPEN, {}, False),
])
async def test_unmute_history_only_claims_verified_majority(tmp_path,
                                                           vote_state, result,
                                                           expect_majority):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: {"status": "member"}},
        payload={"capability": "unmute",
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    try:
        _add_vote(stack.vote_store, vote_id="v1", state=vote_state,
                  result=result)
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @quiet_target", reply=None)
        assert out.status == STATUS_NO_ACTION, out
        assert "большинство проголосовало против" not in out.text.lower()
        if vote_state == VOTE_OPEN:
            assert "голосование еще идет" in out.text.lower()
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_unmute_history_ignores_other_target_and_other_chat(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: {"status": "member"}},
        payload={"capability": "unmute",
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    try:
        _add_vote(stack.vote_store, vote_id="other-target", target=OTHER,
                  result={"approved": False, "yes": 0, "no": 9})
        _add_vote(stack.vote_store, vote_id="other-chat",
                  chat_id=-1009999999999,
                  result={"approved": False, "yes": 0, "no": 9})
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @quiet_target", reply=None)
        assert out.status == STATUS_NO_ACTION
        assert "большинство" not in out.text.lower()
    finally:
        _close_stack(stack)


# ---------------------------------------------------------------------------
# §5 private windows / delivery
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_real_sqlite_link_redeems_once_and_handles_legacy_zero(tmp_path):
    path = str(tmp_path / "panel.db")
    store = SQLitePanelDraftStore(path)
    try:
        link = await wd.create_link(
            store, owner_user_id=71, source_chat_id=-111,
            source_thread_id=None, session_token="test-draft")
        assert link is not None
        # Raw SQL: an unconsumed row stores SQL NULL, not 0.
        row = store._conn.execute(
            "SELECT consumed_at FROM shop_panel_links WHERE token=?",
            (link.token,)).fetchone()
        assert row[0] is None
    finally:
        store.close()
    # Reopen the same SQLite database before redemption.
    store2 = SQLitePanelDraftStore(path)
    try:
        found = store2.latest_active_link(71)
        assert found is not None and found.token == link.token
        assert await wd.consume_link(
            store2, link.token, owner_user_id=72) is None
        got = await wd.consume_link(
            store2, link.token, owner_user_id=71)
        assert got is not None and got.source_chat_id == -111
        assert await wd.consume_link(
            store2, link.token, owner_user_id=71) is None
        assert store2.latest_active_link(71) is None
        # Legacy row with consumed_at = 0 remains compatible and single-use.
        legacy = await wd.create_link(
            store2, owner_user_id=72, source_chat_id=-222,
            source_thread_id=7, session_token="old")
        store2._conn.execute(
            "UPDATE shop_panel_links SET consumed_at=0 WHERE token=?",
            (legacy.token,))
        store2._conn.commit()
        assert store2.latest_active_link(72).token == legacy.token
        old = await wd.consume_link(
            store2, legacy.token, owner_user_id=72)
        assert old is not None
        assert await wd.consume_link(
            store2, legacy.token, owner_user_id=72) is None
    finally:
        store2.close()


class _EphemeralBot:
    id = 42

    def __init__(self, *, response=None, fail_private=False):
        self.response = response
        self.fail_private = fail_private
        self.sent = []
        self.deleted = []
        self.deleted_ephemeral = []
        self.edited_markup = []

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == self.id:
            return SimpleNamespace(status="administrator",
                                   can_restrict_members=True,
                                   can_delete_messages=True,
                                   can_pin_messages=True,
                                   can_manage_chat=True,
                                   user=SimpleNamespace(id=self.id, is_bot=True))
        return SimpleNamespace(status="member", is_member=True)

    async def get_chat_administrators(self, chat_id):
        return []

    async def send_message(self, **kwargs):
        self.sent.append(dict(kwargs))
        if kwargs.get("ephemeral_message_parameters") is None \
                and int(kwargs.get("chat_id", 0)) > 0 and self.fail_private:
            raise RuntimeError("private blocked")
        if self.response is not None:
            return self.response(kwargs)
        return SimpleNamespace(message_id=999)

    async def send_photo(self, **kwargs):
        return await self.send_message(**kwargs)

    async def edit_message_reply_markup(self, **kwargs):
        self.edited_markup.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_reply_markup(self, **kwargs):
        self.edited_markup.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        if int(message_id) <= 0:
            raise AssertionError("ordinary delete with zero id")
        self.deleted.append({"chat_id": int(chat_id),
                             "message_id": int(message_id)})
        return True

    async def delete_ephemeral_message(self, **kwargs):
        assert int(kwargs.get("ephemeral_message_id", 0)) > 0
        assert kwargs.get("receiver_user_id")
        self.deleted_ephemeral.append(dict(kwargs))
        return True

    async def edit_message_text(self, **kwargs):
        return True

    async def edit_ephemeral_message_text(self, **kwargs):
        return True


@pytest.mark.asyncio
async def test_ordinary_message_id_never_accepted_as_ephemeral(tmp_path):
    store = SQLitePanelDraftStore(str(tmp_path / "d.db"))
    try:
        # A transport that returns an ordinary group message id for an
        # ephemeral request is an unexpected public post: revoke/delete it and
        # never record it as private delivery or duplicate personal content.
        bot = _EphemeralBot(
            response=lambda kw: SimpleNamespace(
                message_id=55,
                chat=SimpleNamespace(id=int(kw.get("chat_id", 0)))),
            fail_private=True)
        outcome = await wd.deliver_owner(
            store, bot, logical_window="panel:x", source_chat_id=-1001,
            source_thread_id=None, owner_user_id=71, text="SECRET",
            event=SimpleNamespace(data="x", id="cb",
                                  from_user=SimpleNamespace(id=71),
                                  message=SimpleNamespace(
                                      chat=SimpleNamespace(id=-1001),
                                      message_id=1)))
        assert outcome.ok is False
        assert bot.deleted == [{"chat_id": -1001, "message_id": 55}]
        assert len(bot.sent) == 1  # no private/duplicate fallback
        rows = store.active_deliveries("panel:x")
        assert all(row.transport != "ephemeral" for row in rows)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_ephemeral_receiver_and_reuse_generation_checks(tmp_path):
    store = SQLitePanelDraftStore(str(tmp_path / "e.db"))
    try:
        # Wrong receiver in returned metadata must not be accepted.
        bot = _EphemeralBot(
            response=lambda kw: SimpleNamespace(
                message_id=0, ephemeral_message_id=77,
                receiver_user=SimpleNamespace(id=999),
                chat=SimpleNamespace(id=int(kw.get("chat_id", 0)))))
        outcome = await wd.deliver_owner(
            store, bot, logical_window="panel:y", source_chat_id=-1001,
            source_thread_id=None, owner_user_id=71, text="SECRET",
            event=SimpleNamespace(
                data="x", id="cb", from_user=SimpleNamespace(id=71),
                message=SimpleNamespace(chat=SimpleNamespace(id=-1001),
                                        message_id=1)))
        assert outcome.ok is False
        assert bot.deleted_ephemeral
        assert bot.deleted_ephemeral[0]["receiver_user_id"] == 999
        # Reused ephemeral id: an old row cannot delete a newer active row.
        from services.shop_panel_store import WindowDelivery
        old = store.register_delivery(WindowDelivery(
            logical_window="old", generation=1, state_version=1,
            purpose="owner_interactive", source_chat_id=-1001,
            source_thread_id=None, owner_user_id=71, recipient_user_id=71,
            recipient_role="buyer", transport="ephemeral",
            delivery_chat_id=-1001, ephemeral_message_id=555,
            expires_at=NOW, delete_due_at=NOW, cleanup_state="active"))
        new = store.register_delivery(WindowDelivery(
            logical_window="new", generation=2, state_version=1,
            purpose="owner_interactive", source_chat_id=-1001,
            source_thread_id=None, owner_user_id=71, recipient_user_id=71,
            recipient_role="buyer", transport="ephemeral",
            delivery_chat_id=-1001, ephemeral_message_id=555,
            expires_at=NOW + timedelta(minutes=5),
            delete_due_at=NOW + timedelta(minutes=5),
            cleanup_state="active"))
        clean_bot = _EphemeralBot()
        out, _ = await wd.delete_delivery_row(store, clean_bot, old)
        assert out == wd.CLEANUP_SUPERSEDED
        assert clean_bot.deleted_ephemeral == []
        assert store.get_delivery(new.id).cleanup_state == "active"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_two_owner_contexts_chooser_and_private_link_topic(tmp_path):
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from tests.test_shop_panel import (
        CHAT as PCHAT, BUYER as PBUYER, add_effect, make_stack,
        settings_values, FakeCallback, FakeMessage,
    )
    from tests.test_shop_private_windows_2026_12_23 import (
        RecordingAdminBot, _stack as pstack, _INTAKE_STORES,
    )
    bot = RecordingAdminBot()
    stack = pstack(bot=bot)
    store = panel_handler._sessions
    try:
        s1 = await store.run_async(
            "create", chat_id=-1001, user_id=PBUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="awaiting_description", panel_message_id=701, thread_id=5)
        s2 = await store.run_async(
            "create", chat_id=-1002, user_id=PBUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="awaiting_description", panel_message_id=702, thread_id=6)
        l1 = await wd.create_link(
            store, owner_user_id=PBUYER, source_chat_id=-1001,
            source_thread_id=5, session_token=s1.token)
        l2 = await wd.create_link(
            store, owner_user_id=PBUYER, source_chat_id=-1002,
            source_thread_id=6, session_token=s2.token)
        msg = FakeMessage("/start shop", bot=bot, user_id=PBUYER,
                          chat_id=PBUYER, chat_type="private", message_id=10)
        await panel_handler.shop_start_command(msg)
        chooser = [item for item in bot.sent
                   if int(item.get("chat_id", 0)) == PBUYER
                   and item.get("reply_markup") is not None]
        assert chooser, "chooser expected"
        callbacks = [b.callback_data for row in
                     chooser[-1]["reply_markup"].inline_keyboard
                     for b in row]
        assert f"sp:pk:{s1.token}" in callbacks
        assert f"sp:pk:{s2.token}" in callbacks
        # Generic entry must not consume either private link.
        assert store.latest_active_link(PBUYER) is not None
        # Foreign user cannot reveal or consume a private link.
        foreign = FakeMessage(f"/start shop_{l1.token}", bot=bot,
                              user_id=99999, chat_id=99999,
                              chat_type="private", message_id=11)
        await panel_handler.shop_start_command(foreign)
        assert (await wd.lookup_link(store, l1.token)).consumed_at is None
        # Clicking the first chooser button opens exactly that draft context.
        picked = FakeMessage("", bot=bot, user_id=PBUYER, chat_id=PBUYER,
                             chat_type="private", message_id=10)
        cb = FakeCallback(f"sp:pk:{s1.token}", bot=bot, user_id=PBUYER,
                          chat_id=PBUYER, message=picked, register=False)
        await panel_handler._handle_pick_session(cb, PBUYER, s1.token)
        r1 = await wd.lookup_link(store, l1.token)
        r2 = await wd.lookup_link(store, l2.token)
        assert r1.consumed_at is not None
        assert r2.consumed_at is None
        active = store.get(-1001, PBUYER)
        assert active is not None and active.token == s1.token
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_observer_copy_allowed_fields_and_terminal_cleanup(tmp_path):
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_panel_store import SQLitePanelDraftStore
    from tests.test_shop_private_windows_2026_12_23 import (
        BUYER as PBUYER, CHAT as PCHAT, RecordingAdminBot, _stack as pstack,
        _INTAKE_STORES, _observer_deliveries, _owner_delivery,
    )
    bot = RecordingAdminBot()
    stack = pstack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "obs.db"))
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        session = store.create(
            chat_id=PCHAT, user_id=PBUYER,
            product_key=ProductKey.TASK, duration_seconds=3600,
            stage="awaiting_description", panel_message_id=701)
        session.description = "СЕКРЕТНЫЙ ТЕКСТ ЗАДАЧИ https://secret.example/x"
        await store.run_async("save", session)
        view = panel.PanelView(
            "СЕКРЕТНЫЙ ТЕКСТ ЗАДАЧИ\nЦена: 50 ★\nОплатить", ())
        msg = SimpleNamespace(text="x", bot=bot, from_user=SimpleNamespace(
            id=PBUYER, first_name="Иван", last_name="",
            username="ivan"), chat=SimpleNamespace(id=PCHAT, type="supergroup"),
            message_id=10)
        await panel_handler._sync_session_observers(
            msg, session, view)
        observers = _observer_deliveries(panel_handler._session_logical(session))
        assert observers
        obs_text = ""
        for send in bot.sent:
            eph = send.get("ephemeral_message_parameters")
            receiver = getattr(eph, "receiver_user_id", None)
            if receiver == 9999:
                obs_text = str(send.get("text") or "")
                assert send.get("reply_markup") is None
        assert "СЕКРЕТНЫЙ ТЕКСТ" not in obs_text
        assert "secret.example" not in obs_text
        assert "50 ★" not in obs_text
        assert "Иван" in obs_text
        assert "Услуга:" in obs_text
        # Completion/cancel removes observer copies.
        session.stage = "cancelled"
        await store.run_async("save", session)
        await panel_handler._sync_session_observers(msg, session, view)
        assert not panel_handler._sessions.active_deliveries(
            panel_handler._session_logical(session),
            purpose="observer", recipient_role="observer")
    finally:
        store.close()
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()


# ---------------------------------------------------------------------------
# §6 duration mode / stale selection
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_long_term_question_not_auto_confirmed_by_repetition(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "quiet_target"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: {"status": "member"}},
        payload={"capability": "mute", "duration_seconds": 400 * 86400,
                 "target_username": "quiet_target",
                 "needs_clarification": False, "action_named": True})
    stack.catalog = stack.catalog
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @quiet_target на 400 дней", reply=None)
        assert out.status == STATUS_CLARIFICATION, out
        assert "long_term_mode" in out.missing
        # Repeating/refreshing the same text does not choose exact.
        out2 = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @quiet_target на 400 дней", reply=None,
            session_id=out.session_id)
        assert out2.status == STATUS_CLARIFICATION
        assert "long_term_mode" in out2.missing
        assert stack.orders.store.list_by_user(BUYER) == []
        # Stale/duplicate mode callback with wrong revision rejected.
        stale = await stack.intake.select_term_mode(
            user_id=BUYER, chat_id=CHAT, session_id=out2.session_id,
            mode="exact", expected_revision=int(out2.revision) - 1)
        assert stale.status == STATUS_CLARIFICATION
        assert "long_term_mode" in stale.missing
        assert stack.orders.store.list_by_user(BUYER) == []
        exact = await stack.intake.select_term_mode(
            user_id=BUYER, chat_id=CHAT, session_id=out2.session_id,
            mode="exact", expected_revision=int(out2.revision))
        assert exact.status == STATUS_PREVIEW, exact
        assert exact.preview["intent"]["duration_seconds"] == 400 * 86400
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_stale_target_button_and_manual_direct_target(tmp_path):
    rows = _dir_rows(_person_row(201, "Мирослав", "Верес", "m_veres"),
                     _person_row(202, "Мирослав", "Кром", "m_krom"))
    stack = _make_stack(
        tmp_path, rows=rows, states={201: {"status": "member"},
                                     202: {"status": "member"}},
        payload={"capability": "mute", "duration_seconds": 3600,
                 "target_fragment": "Мирославу", "target_mention": "Мирославу",
                 "needs_clarification": False, "action_named": True})
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут Мирославу на час", reply=None)
        assert out.status == STATUS_CLARIFICATION
        assert {o["id"] for o in out.preview["target_options"]} == {"201",
                                                                    "202"}
        stale = await stack.intake.select_target(
            user_id=BUYER, chat_id=CHAT, session_id=out.session_id,
            target_user_id=201,
            expected_revision=int(out.revision) - 1)
        assert stale.status == STATUS_CLARIFICATION
        assert "target" in " ".join(stale.missing)
        chosen = await stack.intake.select_target(
            user_id=BUYER, chat_id=CHAT, session_id=out.session_id,
            target_user_id=202, expected_revision=int(out.revision))
        assert chosen.status == STATUS_PREVIEW, chosen
        assert chosen.preview["intent"]["target_user_id"] == 202
        # Wrong owner cannot use the session.
        foreign = await stack.intake.select_target(
            user_id=BUYER + 500, chat_id=CHAT, session_id=out.session_id,
            target_user_id=201)
        assert foreign.status == "not_owner"
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_alias_empty_after_delete_and_read_error_are_not_stale(
        tmp_path, monkeypatch):
    from services import summary_aliases as sa
    from services.shop_moderation_intake import ShopModerationIntake

    stack = _make_stack(
        tmp_path, rows=_dir_rows(_person_row(TARGET, "Тихий", "", "tihiy")),
        states={TARGET: {"status": "member"}},
        payload={"capability": "mute", "duration_seconds": 3600,
                 "target_username": "tihiy", "needs_clarification": False,
                 "action_named": True})
    try:
        intake = stack.intake
        # Confirmed empty alias map (intentional delete) -> no stale injection.
        async def _empty(chat_id):
            r = sa.AliasResolver({"1": "Старый"})
            return sa.AliasResolver({}, scope_report={
                "ok": True, "global": 0, "chat": 0})
        monkeypatch.setattr(sa, "build_alias_resolver", _empty)
        aliases, ok = await intake._alias_map_with_status(CHAT)
        assert aliases == {} and ok is True
        # Source read failure is explicit, never a fake complete map.
        async def _broken(chat_id):
            return sa.AliasResolver({"1": "Старый"}, scope_report={
                "ok": False, "global": 1, "chat": 0,
                "invalid_json": ["global_unavailable"]})
        monkeypatch.setattr(sa, "build_alias_resolver", _broken)
        aliases2, ok2 = await intake._alias_map_with_status(CHAT)
        assert aliases2 == {} and ok2 is False
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_exact_username_and_same_id_conflict_rules(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "tihiy"),
                     _person_row(OTHER, "Иной", "", "other_user"))
    bot = _StateBot(states={TARGET: {"status": "member"},
                            OTHER: {"status": "member"}},
                    users={TARGET: SimpleNamespace(
                        id=TARGET, is_bot=False, username="tihiy",
                        first_name="Тихий", last_name=""),
                           OTHER: SimpleNamespace(
                        id=OTHER, is_bot=False, username="other_user",
                        first_name="Иной", last_name="")})
    stack = _make_stack(
        tmp_path / "conflict", rows=rows, bot=bot,
        payload={"capability": "mute", "duration_seconds": 3600,
                 "target_username": "tihiy", "target_mention": "Иному",
                 "target_fragment": "Иному",
                 "needs_clarification": False, "action_named": True})
    try:
        # Explicit name points at OTHER while typed @username resolves TARGET:
        # conflicting direct bindings ask instead of silently choosing one.
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут Иному @tihiy на час", reply=None)
        assert out.status == STATUS_CLARIFICATION, out
        assert "target" in " ".join(out.missing)
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close_stack(stack)
    # All direct bindings to one ID need no extra question.
    stack2 = _make_stack(
        tmp_path / "same", rows=rows, bot=bot,
        payload={"capability": "mute", "duration_seconds": 3600,
                 "target_username": "tihiy", "target_mention": "Тихому",
                 "target_fragment": "Тихому", "needs_clarification": False,
                 "action_named": True})
    try:
        out2 = await stack2.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @tihiy (Тихому) на час", reply=None)
        assert out2.status == STATUS_PREVIEW, out2
        assert out2.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close_stack(stack2)


@pytest.mark.asyncio
async def test_confirm_revalidates_changed_username_binding(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "tihiy"))
    bot = _StateBot(
        states={TARGET: {"status": "member"}},
        users={TARGET: SimpleNamespace(
            id=TARGET, is_bot=False, username="tihiy",
            first_name="Тихий", last_name="")})
    stack = _make_stack(
        tmp_path, rows=rows, bot=bot,
        payload={"capability": "mute", "duration_seconds": 3600,
                 "target_username": "tihiy", "needs_clarification": False,
                 "action_named": True})
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @tihiy на час", reply=None)
        assert preview.status == STATUS_PREVIEW, preview
        # The login binding changed before confirmation: old choice stops.
        bot.users[TARGET].username = "renamed_user"
        confirm = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirm.status == STATUS_CLARIFICATION, confirm
        assert "target_identity_changed" in confirm.missing
        assert stack.orders.store.list_by_user(BUYER) == []
        assert bot.invoices == []
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_unmute_execution_checks_fresh_state_before_telegram(tmp_path):
    bot = _StateBot(states={TARGET: {"status": "member"}})
    out = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": "unmute", "target_user_id": TARGET},
        until_ts=None, authority=None, db=None, now=1000)
    assert out.ok is False
    assert out.reason == "no_active_mute"
    assert bot.restrict_calls == []


@pytest.mark.asyncio
async def test_unmute_active_shop_mute_preview_and_no_duplicate_offer_read(
        tmp_path, monkeypatch):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "tihiy"))
    restricted_perms = SimpleNamespace(
        can_send_messages=False, can_send_photos=False,
        can_send_videos=False, can_send_documents=False,
        can_send_audios=False, can_send_voice_notes=False,
        can_send_video_notes=False, can_send_other_messages=False)
    bot = _StateBot(
        states={TARGET: {"status": "restricted", "is_member": True,
                         "permissions": restricted_perms}},
        users={TARGET: SimpleNamespace(
            id=TARGET, is_bot=False, username="tihiy",
            first_name="Тихий", last_name="")})
    reads = {"count": 0}
    original_get = bot.get_chat_member

    async def counted(chat_id, user_id):
        if int(user_id) == TARGET:
            reads["count"] += 1
        return await original_get(chat_id, user_id)
    bot.get_chat_member = counted
    async def _shop_origin(*args, **kwargs):
        return True
    monkeypatch.setattr(mi, "reverse_has_shop_origin", _shop_origin)
    stack = _make_stack(
        tmp_path, rows=rows, bot=bot,
        payload={"capability": "unmute",
                 "target_username": "tihiy", "needs_clarification": False,
                 "action_named": True})
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, сними мут с @tihiy", reply=None)
        assert out.status == STATUS_PREVIEW, out
        intent = out.preview["intent"]
        assert intent["target_user_id"] == TARGET
        assert "restriction_expected_indefinite" in intent
        assert reads["count"] <= 3  # target lookup + verify_target + one assessment
    finally:
        _close_stack(stack)


@pytest.mark.asyncio
async def test_private_link_failure_reissues_single_bound_key(tmp_path):
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from tests.test_shop_private_windows_2026_12_23 import (
        BUYER as PBUYER, RecordingAdminBot, _stack as pstack,
        _INTAKE_STORES,
    )
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = pstack(bot=bot)
    store = panel_handler._sessions
    try:
        session = await store.run_async(
            "create", chat_id=-1001, user_id=PBUYER,
            product_key=ProductKey.TASK, duration_seconds=3600,
            stage="awaiting_clarification", panel_message_id=701,
            thread_id=None)
        session.description = "Напомни"
        await store.run_async("save", session)
        link = await wd.create_link(
            store, owner_user_id=PBUYER, source_chat_id=-1001,
            source_thread_id=None, session_token=session.token)
        msg = SimpleNamespace(
            text=f"/start shop_{link.token}", bot=bot,
            chat=SimpleNamespace(id=PBUYER, type="private"),
            from_user=SimpleNamespace(id=PBUYER, first_name="User",
                                      username="user", is_bot=False),
            message_id=10)
        await panel_handler.shop_start_command(msg)
        assert (await wd.lookup_link(store, link.token)).consumed_at is not None
        active = await asyncio.to_thread(
            store.active_links, PBUYER, panel_handler._store_now())
        matching = [item for item in active
                    if item.session_token == session.token]
        assert len(matching) == 1
        # The active key remains available for retry into the same draft;
        # a private transport failure must not create duplicate keys.
        assert len(active) == 1
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_public_hint_registered_and_removed_on_continuation(tmp_path):
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel
    from tests.test_shop_private_windows_2026_12_23 import (
        BUYER as PBUYER, RecordingAdminBot, _stack as pstack,
        _INTAKE_STORES,
    )
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    bot.sent.clear()
    stack = pstack(bot=bot)
    store = panel_handler._sessions
    try:
        event = SimpleNamespace(
            bot=bot,
            from_user=SimpleNamespace(id=PBUYER, first_name="User",
                                      username="user", is_bot=False),
            chat=SimpleNamespace(id=-1001, type="supergroup"),
            message_id=10, message_thread_id=None,
            _thread_scope_normalized=True,
            reply_to_message=None)
        await panel_handler._send_neutral_shop_entry(event)
        win = await asyncio.to_thread(
            store.window, -1001, PBUYER, kind="public_hint",
            thread_id=None)
        assert win is not None
        # Successful continuation removes the hint by its registered id.
        await panel_handler._clear_public_hint(
            bot, chat_id=-1001, user_id=PBUYER, thread_id=None)
        assert any(item.get("message_id") == win.message_id
                   and int(item.get("chat_id")) == -1001
                   for item in bot.deleted)
        assert await asyncio.to_thread(
            store.window, -1001, PBUYER, kind="public_hint",
            thread_id=None) is None
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_duration_365_366_and_boundary_modes(tmp_path):
    from tests.test_shop_moderation_intake import _stack as intake_stack
    from tests.test_moderation_natural_target_resolution import (
        LightWorkerDb, _member_row_with_username, _directory_bot,
        MEMBER_ID,
    )
    from services.shop_catalog import ProductKey

    def payload(seconds):
        return json.dumps({
            "capability": "mute", "duration_seconds": seconds,
            "target_username": "dur_user", "needs_clarification": False,
            "action_named": True})

    for seconds, days, expected in (
            (365 * 86400, 365, STATUS_PREVIEW),
            (366 * 86400, 366, STATUS_PREVIEW),
            (366 * 86400 + 1, 367, STATUS_CLARIFICATION)):
        db = LightWorkerDb([_member_row_with_username("dur_user")])
        stack = intake_stack(
            tmp_path / str(seconds), db=db,
            bot=_directory_bot(usernames={MEMBER_ID: "dur_user"}),
            llm_payload=payload(seconds))
        try:
            out = await stack.intake.describe(
                user_id=BUYER, chat_id=CHAT, product_key="moderation",
                text=f"Бот, замуть @dur_user на {days} дней", reply=None)
            assert out.status == expected, (days, out)
            if expected == STATUS_PREVIEW:
                assert out.preview["intent"]["duration_seconds"] == seconds
                assert out.preview["intent"].get("indefinite", False) is False
            else:
                assert "long_term_mode" in out.missing
                assert "366" in out.question
        finally:
            _close_stack(stack)


@pytest.mark.asyncio
async def test_duration_change_resets_prior_mode_choice(tmp_path):
    rows = _dir_rows(_person_row(TARGET, "Тихий", "", "tihiy"))
    stack = _make_stack(
        tmp_path, rows=rows, states={TARGET: {"status": "member"}},
        payload={"capability": "mute", "duration_seconds": 400 * 86400,
                 "target_username": "tihiy", "needs_clarification": False,
                 "action_named": True})
    try:
        out = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Мут @tihiy на 400 дней", reply=None)
        assert out.status == STATUS_CLARIFICATION
        # Edit the term to a different long term: old pending mode is reset.
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=out.session_id,
            field="duration", duration_seconds=410 * 86400)
        assert edited.status == STATUS_CLARIFICATION
        assert "long_term_mode" in edited.missing
        assert int(edited.preview["requested_duration_seconds"]) == 410 * 86400
    finally:
        _close_stack(stack)


def test_web_cancel_choice_short_circuits_before_offer_epoch():
    source = Path("web/app.js").read_text(encoding="utf-8")
    marker = "if (kind === 'mode' && option.id === 'cancel') {"
    assert marker in source
    pos = source.index(marker)
    after = source[pos:]
    assert "return this.shopCancelIntake();" in after[:160]
    # The guard sits after busy/session checks but before shopOfferNextEpoch.
    before = source[max(0, pos - 500):pos]
    assert "this.shopIntakeBusy" in before and "session_id" in before
    assert "shopOfferNextEpoch" not in before


def test_direct_refusal_instruction_has_no_system_stars_suffix():
    source = Path("services/direct_chat_service.py").read_text(
        encoding="utf-8")
    assert "не исполнено и не списано" not in source
    assert "Звёзды пока не списаны" not in source
