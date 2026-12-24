"""MODERATION-INTERACTION production-path fix.

These tests drive the *production* post-vote executor
(``ShopVoteLifecycle._apply_moderation``) with real durable stores and the real
effect-authority/journal boundary.  Telegram is a stateful fake at the native
boundary only: it applies restrictions/bans/deletes exactly as Telegram would,
so the next read observes the changed state.

Covered defects (owner matrix §14 rows):
* MI-ACC-01/10 accumulation uses the actual current end (row 2,3,4,5,6,9,13);
* MI-ACC-02 no-effect reverse/delete is refused before native (rows 15,16,21);
* MI-ACC-03 ban supersedes the old mute obligation (rows 18,19);
* MI-ACC-04 unmute lifts only its own contribution (rows 20,34);
* MI-ACC-05 finite effects use the same authority/journal (rows 25,27,28);
* MI-ACC-08 the vote plan input carries the projected total/current state.
"""
from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace

from aiogram.types import (ChatMemberRestricted, ChatMemberBanned,
                           ChatMemberMember, ChatPermissions)

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services import moderation_interaction as interaction
from services import obligation_effects as effects
from services import obligation_model as model
from services import shop_grants
from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services.database import DatabaseService
from services.shop_catalog import (
    AuthorizationSource, Directive, ProductKey, ProductScope, Quote, ShopCatalog,
    MappingSettings)
from services.shop_orders import (
    FinancialState, Order, OrderStatus, OrderService, PaymentRecord,
)
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort, ShopVoteLifecycle, ShopVoteLifecycleWorker,
)
from services.shop_votes import (
    KIND_MODERATION, VOTE_EXECUTED, VOTE_EXECUTING, ShopVoteStore, VoteRecord)

NOW = 1_700_000_000
HOUR = 3600
DAY = 86400
CHAT = -1001234567890
BUYER = 501
TARGET = 555
BOT_ID = 42

_ALL_SEND = {name: True for name in moderation.SEND_PERMISSION_FIELDS}


class StatefulBot:
    """Telegram fake that enforces and reports the real restriction state."""

    id = BOT_ID

    def __init__(self) -> None:
        self.members: dict[int, dict] = {}
        self.calls: list[tuple[str, dict]] = []
        self.deleted: set[tuple[int, int]] = set()
        self.edits: list[dict] = []
        self._next_message = 1000
        self.fail_restrict_once = False
        self.restrict_error: BaseException | None = None

    # scenario helpers -----------------------------------------------------
    def seed_member(self, user_id: int = TARGET, *, permissions=None,
                    muted: bool = False, until: int = 0,
                    banned: bool = False, status: str | None = None
                    ) -> None:
        if permissions is None:
            permissions = ({name: False
                            for name in moderation.SEND_PERMISSION_FIELDS}
                           if (muted or banned) else _ALL_SEND)
        self.members[int(user_id)] = {
            "status": status or ("kicked" if banned else
                                 ("restricted" if muted or not all(permissions.values()) else "member")),
            "is_member": not banned,
            "until": int(until),
            "permissions": dict(permissions),
        }

    def state(self, user_id: int = TARGET) -> dict:
        return self.members.get(int(user_id)) or self.seed_member(user_id) \
            or self.members[int(user_id)]

    # Telegram boundary ----------------------------------------------------
    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               permissions=ChatPermissions(**_ALL_SEND))

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == self.id:
            return SimpleNamespace(
                status="administrator", is_member=True,
                can_restrict_members=True, can_delete_messages=True,
                can_send_polls=True, can_pin_messages=True,
                user=SimpleNamespace(id=uid, is_bot=True, username="bot",
                                     first_name="B", last_name=""))
        entry = self.members.get(uid)
        if entry is None:
            entry = {"status": "member", "is_member": True, "until": 0,
                     "permissions": dict(_ALL_SEND)}
            self.members[uid] = entry
        data = {"status": entry["status"],
                "user": {"id": uid, "is_bot": False, "username": f"u{uid}",
                         "first_name": f"U{uid}"}}
        if entry["status"] == "restricted":
            return ChatMemberRestricted.model_validate({
                **data, **entry["permissions"], "is_member": entry["is_member"],
                "until_date": entry["until"], "can_change_info": False,
                "can_invite_users": False, "can_pin_messages": False,
                "can_manage_topics": False, "can_react_to_messages": False,
                "can_edit_tag": False})
        if entry["status"] == "kicked":
            return ChatMemberBanned.model_validate({**data, "until_date": entry["until"]})
        return ChatMemberMember.model_validate(data)

    async def restrict_chat_member(self, **kwargs):
        if self.restrict_error is not None:
            raise self.restrict_error
        if self.fail_restrict_once:
            self.fail_restrict_once = False
            raise RuntimeError("transient telegram failure")
        uid = int(kwargs["user_id"])
        permissions = kwargs["permissions"].model_dump(exclude_none=True)
        until = int(kwargs.get("until_date", 0) or 0)
        self.members[uid] = {
            "status": ("member" if all(permissions.get(name) for name in moderation.SEND_PERMISSION_FIELDS)
                       else "restricted"),
            "is_member": True, "until": until,
            "permissions": {name: bool(permissions.get(name, False))
                            for name in moderation.SEND_PERMISSION_FIELDS},
        }
        self.calls.append(("restrict", dict(kwargs)))

    async def ban_chat_member(self, **kwargs):
        uid = int(kwargs["user_id"])
        self.members[uid] = {
            "status": "kicked", "is_member": False,
            "until": int(kwargs.get("until_date", 0) or 0),
            "permissions": {name: False
                            for name in moderation.SEND_PERMISSION_FIELDS},
        }
        self.calls.append(("ban", dict(kwargs)))

    async def unban_chat_member(self, **kwargs):
        uid = int(kwargs["user_id"])
        self.members[uid] = {
            "status": "member", "is_member": True, "until": 0,
            "permissions": dict(_ALL_SEND)}
        self.calls.append(("unban", dict(kwargs)))

    async def delete_message(self, chat_id, message_id):
        key = (int(chat_id), int(message_id))
        if key in self.deleted:
            raise RuntimeError("message to delete not found")
        self.deleted.add(key)
        self.calls.append(("delete", {"chat_id": int(chat_id),
                                      "message_id": int(message_id)}))

    async def send_message(self, **kwargs):
        self._next_message += 1
        self.calls.append(("send", dict(kwargs)))
        return SimpleNamespace(message_id=self._next_message)

    async def edit_message_text(self, **kwargs):
        self.edits.append(dict(kwargs))
        self.calls.append(("edit", dict(kwargs)))
        return True


class OrdersAdapter:
    def __init__(self, store: SQLiteShopStore) -> None:
        self.store = store
        self.orders = OrderService(store, ShopCatalog(settings=MappingSettings({})))

    def mark_delivered(self, *args, **kwargs):
        return self.orders.mark_delivered(*args, **kwargs)

    def mark_refund_attention(self, *args, **kwargs):
        return self.orders.mark_refund_attention(*args, **kwargs)

    def cancel(self, *args, **kwargs):
        return self.orders.cancel(*args, **kwargs)


@pytest_asyncio.fixture()
async def stack(tmp_path):
    path = str(tmp_path / "moderation-production-fix.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path)
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db, now_fn=lambda: NOW)
    try:
        yield SimpleNamespace(db=db, store=store, vote_store=vote_store,
                              bot=bot, lifecycle=lifecycle, path=path)
    finally:
        vote_store.close()
        store.close()
        await db.close()


def _params(*, capability: str, duration: int | None = None,
            indefinite: bool = False, message_id: int | None = None,
            target_user_id: int | None = TARGET,
            match_media: str | None = None,
            schedule: dict | None = None,
            effect_duration_seconds: int | None = None) -> dict:
    params: dict = {"capability": capability, "chat_id": CHAT,
                    "target_username": "u555", "proposal_ref": "sess"}
    if target_user_id is not None:
        params["target_user_id"] = int(target_user_id)
    if message_id is not None:
        params["message_id"] = int(message_id)
    if match_media:
        params["match_media"] = str(match_media)
    if schedule:
        params["schedule"] = dict(schedule)
        if effect_duration_seconds is not None:
            params["effect_duration_seconds"] = int(effect_duration_seconds)
    if indefinite:
        params["indefinite"] = True
    elif duration is not None:
        params["duration_seconds"] = int(duration)
    return params


async def _make_vote(stack, *, vote_id: str, capability: str,
                     duration: int | None = None,
                     indefinite: bool = False,
                     message_id: int | None = None,
                     target_user_id: int | None = TARGET,
                     match_media: str | None = None,
                     schedule: dict | None = None,
                     effect_duration_seconds: int | None = None,
                     paid: bool = False):
    params = _params(capability=capability, duration=duration,
                     indefinite=indefinite, message_id=message_id,
                     target_user_id=target_user_id,
                     match_media=match_media, schedule=schedule,
                     effect_duration_seconds=effect_duration_seconds)
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    quote = Quote(
        quote_id=f"q-{vote_id}", revision=1,
        product_key=ProductKey.MODERATION, scope=ProductScope.CHAT,
        chat_id=CHAT, origin_chat_id=CHAT,
        duration_seconds=(0 if indefinite else int(duration or 0)),
        directives=(Directive.MODERATION_ACTION,),
        list_price_xtr=(100 if paid else 0),
        actual_price_xtr=(100 if paid else 0), currency="XTR",
        authorization_source=(AuthorizationSource.STARS if paid
                              else AuthorizationSource.ZERO_PRICE),
        pricing_revision="p1", nonce=vote_id,
        terms={
            "params": dict(params),
            "indefinite": bool(indefinite),
            "checkout_confirmation": {
                "revision": 1,
                "action": moderation.canonical_checkout_action(capability),
            },
        },
        frozen_at=now_dt, indefinite=bool(indefinite))
    order = Order(
        order_id=f"order-{vote_id}", product_key=ProductKey.MODERATION,
        buyer_user_id=BUYER, chat_id=CHAT, origin_chat_id=CHAT,
        status=OrderStatus.EXECUTING, quote=quote, draft_revision=1,
        created_at=now_dt, updated_at=now_dt, version=1,
        financial_state=(FinancialState.STARS_PAID if paid
                         else FinancialState.ZERO_PRICE),
        payment=(PaymentRecord(
            charge_id=f"charge-{vote_id}", amount_xtr=100, currency="XTR",
            payer_user_id=BUYER, payload_nonce=vote_id, paid_at=now_dt)
            if paid else None))
    stack.store.create(order)
    port = shop_grants.ActionGrantsPort(stack.db)
    grant_id = await port.issue_for_order(order)
    assert grant_id
    stack.vote_store.create(VoteRecord(
        vote_id=vote_id, kind=KIND_MODERATION,
        order_id=order.order_id, grant_id=grant_id, chat_id=CHAT,
        scope_key=grants.scope_key_for(CHAT), buyer_user_id=BUYER,
        revision=1, state=VOTE_EXECUTING, intent=dict(params),
        question="Действие?", proposal_text=capability,
        created_at=NOW, updated_at=NOW))
    return order, stack.vote_store.get(vote_id)


async def _seed_mute_effect(stack, *, operation: str, duration: int,
                            target: int = TARGET):
    """Seed a shop-applied mute with its real authority/journal/directive."""
    grant = await grants.issue_grant(
        stack.db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
        chat_id=CHAT, capabilities=("shop_moderation_action",),
        scope={"params": {"capability": "mute", "target_user_id": target,
                          "chat_id": CHAT}},
        source_kind=grants.SOURCE_SYSTEM, ttl_seconds=800 * DAY, now=NOW)
    assert grant.issued
    from services import effect_authority
    authority = effect_authority.AuthorityContext(
        obligation_id=model.new_obligation_id(),
        grant_id=grant.grant.grant_id, grant_generation=grant.grant.generation,
        scope_key=grants.scope_key_for(CHAT),
        capability="shop_moderation_action",
        target={"capability": "mute", "target_user_id": target,
                "chat_id": CHAT},
        operation_key=operation, actor_user_id=BUYER, basis="system")
    plan = interaction.plan_between(NOW, NOW + duration)
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": target,
                "duration_seconds": duration},
        until_ts=NOW + duration, authority=authority, db=stack.db, now=NOW,
        plan=plan, resource_key=interaction.resource_key(
            CHAT, target, "mute"), schedule_renewal=True)
    assert outcome.ok, outcome.reason
    return authority


@pytest.mark.asyncio
async def test_extension_accumulates_actual_remaining_time(stack):
    # Existing 3 h mute (e.g. an earlier shop purchase); 12 h extension.
    stack.bot.seed_member(muted=True, until=NOW + 3 * HOUR)
    _, vote = await _make_vote(stack, vote_id="extend", capability="mute",
                               duration=12 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert len(restrict) == 1
    assert restrict[0][1]["until_date"] == NOW + 15 * HOUR
    assert stack.vote_store.get("extend").state == "executed"


@pytest.mark.asyncio
async def test_sequential_extensions_keep_every_purchased_hour(stack):
    stack.bot.seed_member(muted=True, until=NOW + 3 * HOUR)
    _, first = await _make_vote(stack, vote_id="ext1", capability="mute",
                                duration=12 * HOUR)
    _, second = await _make_vote(stack, vote_id="ext2", capability="mute",
                                 duration=12 * HOUR)
    assert await stack.lifecycle._apply_moderation(first, {}, NOW) is True
    assert await stack.lifecycle._apply_moderation(second, {}, NOW) is True
    ends = [c[1]["until_date"] for c in stack.bot.calls
            if c[0] == "restrict"]
    assert ends == [NOW + 15 * HOUR, NOW + 27 * HOUR]


@pytest.mark.asyncio
async def test_concurrent_extensions_are_serialized_per_resource(stack):
    stack.bot.seed_member(muted=True, until=NOW + 3 * HOUR)
    _, a = await _make_vote(stack, vote_id="conc-a", capability="mute",
                            duration=12 * HOUR)
    _, b = await _make_vote(stack, vote_id="conc-b", capability="mute",
                            duration=12 * HOUR)
    results = await asyncio.gather(
        stack.lifecycle._apply_moderation(a, {}, NOW),
        stack.lifecycle._apply_moderation(b, {}, NOW))
    assert results == [True, True]
    ends = [c[1]["until_date"] for c in stack.bot.calls
            if c[0] == "restrict"]
    assert ends == [NOW + 15 * HOUR, NOW + 27 * HOUR]


@pytest.mark.asyncio
async def test_repeated_executor_never_duplicates_the_native_call(stack):
    stack.bot.seed_member(muted=True, until=NOW + 3 * HOUR)
    _, vote = await _make_vote(stack, vote_id="replay", capability="mute",
                               duration=12 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is False
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert len(restrict) == 1
    # The finite path now has a durable applied journal row.
    row = await effects.get_effect(
        stack.db.db, model.effect_key("vote:replay:moderation", -1, -1))
    assert row is not None and row["state"] == model.EFFECT_APPLIED


@pytest.mark.asyncio
async def test_unmute_of_member_is_refused_before_native_and_journaled(
        stack):
    stack.bot.seed_member()
    _, vote = await _make_vote(stack, vote_id="nomute", capability="unmute")
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is False
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    assert stack.vote_store.get("nomute").state == "failed"
    decision, state, applicability = await moderation.assess_intent(
        stack.bot, stack.db, chat_id=CHAT,
        intent=_params(capability="unmute"), now=NOW)
    assert decision.reason == interaction.REASON_NOT_RESTRICTED
    assert applicability == interaction.REASON_NOT_RESTRICTED


@pytest.mark.asyncio
async def test_unmute_preserves_an_independent_admin_photo_restriction(stack):
    # Admin already forbade photos before the shop mute.  The shop mute
    # snapshots that, so the reverse must keep photos blocked.
    stack.bot.seed_member(permissions={**_ALL_SEND, "can_send_photos": False})
    _, mute_vote = await _make_vote(stack, vote_id="mute-photo",
                                    capability="mute", duration=HOUR)
    assert await stack.lifecycle._apply_moderation(mute_vote, {}, NOW) is True
    _, unmute_vote = await _make_vote(stack, vote_id="unmute-photo",
                                      capability="unmute")
    assert await stack.lifecycle._apply_moderation(
        unmute_vote, {}, NOW) is True
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert len(restrict) == 2                     # one mute, one unmute
    payload = restrict[1][1]["permissions"].model_dump(exclude_none=True)
    assert payload["can_send_messages"] is True
    assert payload["can_send_photos"] is False
    assert payload["can_send_videos"] is True


@pytest.mark.asyncio
async def test_unmute_of_a_manual_admin_mute_is_not_sold(stack):
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    _, vote = await _make_vote(stack, vote_id="admin-mute",
                               capability="unmute")
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is False
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    assert stack.vote_store.get("admin-mute").state == "failed"
    decision, _, applicability = await moderation.assess_intent(
        stack.bot, stack.db, chat_id=CHAT,
        intent=_params(capability="unmute"), now=NOW)
    assert applicability == moderation.REASON_PROTECTED_RESTRICTION


@pytest.mark.asyncio
async def test_extension_of_a_long_term_keeps_the_remaining_logical_chain(
        stack):
    stack.bot.seed_member()
    await _seed_mute_effect(stack, operation="seed-long", duration=400 * DAY)
    _, vote = await _make_vote(stack, vote_id="extend-long",
                               capability="mute", duration=12 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    active = await md.list_directives(
        stack.db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE,))
    mute = [d for d in active
            if str(d.targets.get("capability")) == "mute"]
    renewals = [d for d in mute
                if str((d.targets or {}).get("kind") or "")
                == "moderation_renewal"]
    guards = [d for d in mute
              if str((d.targets or {}).get("kind") or "")
              == "moderation_deferred"]
    # One canonical renewal chain and one durable join guard (mute now
    # survives voluntary exit/return just like ban); no duplicate chains.
    assert len(renewals) == 1
    assert len(guards) == 1
    assert int(renewals[0].expires_at) == NOW + 400 * DAY + 12 * HOUR
    # The immediate native call is still platform-bounded (never permanent).
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert restrict[-1][1]["until_date"] == NOW + 366 * DAY


@pytest.mark.asyncio
async def test_manual_lift_invalidates_a_stale_shop_chain(
        stack):
    stack.bot.seed_member()
    await _seed_mute_effect(stack, operation="seed-lapsed", duration=400 * DAY)
    # An administrator lifted the mute before the first platform window ended.
    # Owner source §2: a local obligation cannot prove a current restriction.
    stack.bot.seed_member()
    _, vote = await _make_vote(stack, vote_id="unmute-lapsed",
                               capability="unmute")
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is False
    assert len([c for c in stack.bot.calls if c[0] == "unban"]) == 0
    assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1
    active = await md.list_directives(
        stack.db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE,))
    assert not any(str(d.targets.get("capability")) == "mute"
                   for d in active)


@pytest.mark.asyncio
async def test_finite_ban_supersedes_the_active_mute_obligation(stack):
    stack.bot.seed_member()
    await _seed_mute_effect(stack, operation="seed-mute", duration=400 * DAY)
    active = await md.list_directives(
        stack.db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE,))
    assert any(str(d.targets.get("capability")) == "mute" for d in active)

    _, ban_vote = await _make_vote(stack, vote_id="ban-over-mute",
                                   capability="ban", duration=DAY)
    assert await stack.lifecycle._apply_moderation(ban_vote, {}, NOW) is True
    active = await md.list_directives(
        stack.db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE,))
    assert not any(str(d.targets.get("capability")) == "mute"
                   for d in active)
    # The old mute contribution is not resurrectable by a stale renewal.
    row = await effects.latest_effect(
        stack.db.db,
        resource_key=interaction.resource_key(CHAT, TARGET, "mute"),
        effect_kind="mute",
        states=(model.EFFECT_APPLIED, model.EFFECT_SUPERSEDED,
                model.EFFECT_REVERTED))
    assert row is not None
    assert row["state"] in (model.EFFECT_SUPERSEDED, model.EFFECT_REVERTED)


@pytest.mark.asyncio
async def test_repeat_delete_is_refused_before_the_second_native_call(stack):
    stack.bot.seed_member()
    _, first = await _make_vote(stack, vote_id="del-1",
                                capability="delete_message", message_id=777)
    assert await stack.lifecycle._apply_moderation(first, {}, NOW) is True
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 777})]
    _, second = await _make_vote(stack, vote_id="del-2",
                                 capability="delete_message", message_id=777)
    assert await stack.lifecycle._apply_moderation(second, {}, NOW) is False
    assert len([c for c in stack.bot.calls if c[0] == "delete"]) == 1
    assert stack.vote_store.get("del-2").state == "failed"
    decision, _, applicability = await moderation.assess_intent(
        stack.bot, stack.db, chat_id=CHAT,
        intent=_params(capability="delete_message", message_id=777,
                       target_user_id=None), now=NOW)
    assert decision.reason == interaction.REASON_MESSAGE_ALREADY_DELETED
    assert applicability == interaction.REASON_MESSAGE_ALREADY_DELETED


@pytest.mark.asyncio
async def test_finite_mute_goes_through_the_effect_authority_journal(stack):
    stack.bot.seed_member()
    _, vote = await _make_vote(stack, vote_id="finite-auth",
                               capability="mute", duration=HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    row = await effects.get_effect(
        stack.db.db, model.effect_key("vote:finite-auth:moderation", -1, -1))
    assert row is not None
    assert row["state"] == model.EFFECT_APPLIED
    assert row["resource_key"] == interaction.resource_key(
        CHAT, TARGET, "mute")


@pytest.mark.asyncio
async def test_roster_finds_a_banned_former_member_beyond_the_active_window(
        tmp_path):
    from services import addressee_resolution as addressees
    path = str(tmp_path / "roster-history.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        former = 700
        await db.save_smart_message(
            former, CHAT, "старое сообщение", None, NOW - 3 * DAY,
            "text", "Бывший Участник")
        active = await db.get_active_participants(
            CHAT, NOW - 24 * HOUR, 150)
        assert not any(int(row["user_id"]) == former for row in active)
        roster = await addressees.build_roster(
            chat_id=CHAT, db=db, bot=None, reply=None, aliases={},
            text="", known_users={}, now_ts=NOW)
        matches = [c for c in roster.candidates if c.user_id == former]
        assert matches, "former/banned participant missing from roster"
        assert "история чата" in matches[0].sources
    finally:
        await db.close()


def test_vote_plan_input_carries_projected_total_and_current_state():
    plan_input, reason = conditions.build_plan_input(
        chat_id=CHAT, capability="mute", duration_seconds=HOUR,
        cadence=1, target_scope="member", target_user_id=TARGET,
        target_present=True, initiator_user_id=BUYER,
        initiator_is_owner=False,
        profile=SimpleNamespace(eligible_voters=5, participant_count=6,
                                confirmed_people=5, known_bots=1,
                                voter_upper_bound=5, identity_coverage=1.0,
                                roster_quality="known", confidence=1.0,
                                data_quality="known", unknown_reasons=[],
                                active_votes=[]),
        bot_rights={"can_restrict_members": True},
        now=NOW, current_restriction={"capability": "mute", "active": True,
                                      "until": NOW + 3 * HOUR},
        projected_total_seconds=15 * HOUR,
        existing_remaining_seconds=3 * HOUR,
        contribution_count=2)
    assert reason == ""
    effect = plan_input["action"]["effect"]
    assert effect["projected_total_seconds"] == 15 * HOUR
    assert effect["existing_remaining_seconds"] == 3 * HOUR
    assert plan_input["action"]["current_restriction"]["active"] is True
    assert plan_input["action"]["contribution_count"] == 2


@pytest.mark.asyncio
async def test_long_delete_rule_respects_media_filter_and_scope(stack):
    """§7: a conditional standing delete must not widen to all messages."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="delete-photo-only", capability="delete_new_messages",
        duration=HOUR, match_media="photo")
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    rules = stack.vote_store.active_rules(CHAT, TARGET)
    assert len(rules) == 1 and rules[0].match_media == "photo"
    # A target's text message is out of scope: no delete, no cadence bump.
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8001,
        media_kind="text") is False
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []
    # A target's photo matches exactly once and is deleted.
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8002,
        media_kind="photo") is True
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 8002})]
    # Another participant is never affected by the target's obligation.
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET + 1, message_id=8003,
        media_kind="photo") is False
    assert len([c for c in stack.bot.calls if c[0] == "delete"]) == 1


@pytest.mark.asyncio
async def test_admin_stop_standing_rule_prevents_future_deletes(stack):
    """M26: the existing stop seam cancels only future standing deletes."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="delete-stop", capability="delete_new_messages",
        duration=DAY)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    assert await stack.lifecycle.standing_rule_live(
        order_id=vote.order_id) is True
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8101) is True
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 8101})]
    assert await stack.lifecycle.stop_standing_rule(
        order_id=vote.order_id, actor_user_id=BUYER,
        actor_source="shop_panel", reason="admin_stop") is True
    assert await stack.lifecycle.standing_rule_live(
        order_id=vote.order_id) is False
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8102) is False
    assert len([c for c in stack.bot.calls if c[0] == "delete"]) == 1
    # The already-applied delete is not reverted by stopping the rule.
    assert (CHAT, 8101) in stack.bot.deleted
    rule = stack.vote_store.active_rules(CHAT, TARGET)
    assert rule == []


@pytest.mark.asyncio
async def test_periodic_moderation_uses_existing_directive_runner(stack):
    """M28: recurring admin effect is a durable directive, not a permanent mute."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-mute", capability="mute",
        duration=2 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    # The vote creates the obligation, not an immediate permanent restriction.
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    active = await md.list_by_order(stack.db.db, vote.order_id)
    assert len(active) == 1
    directive = active[0]
    assert directive.state == md.STATE_ACTIVE
    assert directive.steps == ({"action": "moderation"},)
    assert directive.targets["effect_duration_seconds"] == 8 * HOUR
    assert directive.expires_at == NOW + 2 * DAY
    assert directive.next_due_at == NOW + DAY, directive.next_due_at
    # The existing runner executes one bounded occurrence at its due instant.
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    runner = md.DirectiveRunner(stack.db, executor=executor,
                                clock=lambda: NOW)
    await runner.run_once(now=NOW + DAY)
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert len(restrict) == 1
    assert restrict[0][1]["until_date"] == NOW + DAY + 8 * HOUR
    # Stopping the periodic obligation stops future occurrences.
    assert await stack.lifecycle.stop_standing_rule(
        order_id=vote.order_id, actor_user_id=BUYER,
        actor_source="shop_panel", reason="admin_stop") is True
    assert await stack.lifecycle.standing_rule_live(
        order_id=vote.order_id) is False

async def _seed_terminal_pending_periodic(stack, *, vote_id: str):
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id=vote_id, capability="mute",
        duration=2 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    pending = {
        "approved": True, "yes": 3, "no": 0,
        "effect_state": "pending", "effect_capability": "mute",
        "effect_indefinite": False, "effect_periodic": True,
        "effect_applied_at": NOW, "effect_until": NOW + 2 * DAY,
        "effect_term_seconds": 2 * DAY,
        "public_result": {"state": "pending", "attempts": 0},
    }
    assert stack.vote_store.transition(
        vote.vote_id, expected=(VOTE_EXECUTING,),
        state=VOTE_EXECUTED, result=pending)
    return stack.vote_store.get(vote.vote_id)


@pytest.mark.asyncio
async def test_periodic_directive_is_created_while_vote_is_executing(
        stack, monkeypatch):
    """The paid obligation exists before the single terminal transition."""
    seen: list[str] = []
    holder: dict[str, str] = {}
    real_create = md.create_directive

    async def _observed_create(db, **kwargs):
        seen.append(stack.vote_store.get(holder["vote_id"]).state)
        return await real_create(db, **kwargs)

    monkeypatch.setattr(md, "create_directive", _observed_create)
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-before-terminal", capability="mute",
        duration=2 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    holder["vote_id"] = vote.vote_id
    assert await stack.lifecycle._apply_moderation(
        vote, {"approved": True, "yes": 3, "no": 0}, NOW) is True
    assert seen == [VOTE_EXECUTING]
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.result["effect_state"] == "scheduled"
    assert fresh.result["public_result"]["state"] == "sent"
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert any("запланировано" in str(text) for text in texts)


@pytest.mark.asyncio
async def test_active_sending_lease_defers_recovery_without_send(stack):
    """An active publisher lease owns delivery; recovery must not send."""
    stack.vote_store._now = lambda: NOW
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-active-lease")
    publisher = ShopVoteStore(stack.path)
    try:
        assert publisher.claim_public_result(
            vote.vote_id, token="publisher", now=NOW) is not None
        before = len([c for c in stack.bot.calls if c[0] == "send"])
        report = await stack.lifecycle.recover_stale(limit=10)
        after = len([c for c in stack.bot.calls if c[0] == "send"])
        assert after == before
        assert vote.vote_id not in report["periodic_pending"]
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "pending"
        assert fresh.result["public_result"]["state"] == "sending"
    finally:
        publisher.close()


@pytest.mark.asyncio
async def test_sent_after_read_is_edited_not_resent(stack):
    """A publisher may complete the pending message before recovery resolves."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-sent-after-read")
    publisher = ShopVoteStore(stack.path)
    try:
        assert publisher.claim_public_result(
            vote.vote_id, token="publisher", now=NOW) is not None
        sent = await stack.bot.send_message(
            chat_id=CHAT, text="Периодическое действие выполняется.")
        assert publisher.complete_public_result(
            vote.vote_id, token="publisher",
            message_id=sent.message_id, now=NOW) is True
        before = len([c for c in stack.bot.calls if c[0] == "send"])
        report = await stack.lifecycle.recover_stale(limit=10)
        after = len([c for c in stack.bot.calls if c[0] == "send"])
        assert vote.vote_id in report["periodic_pending"]
        assert after == before
        assert len(stack.bot.edits) == 1
        assert stack.bot.edits[0]["message_id"] == sent.message_id
        assert "запланировано" in str(stack.bot.edits[0]["text"])
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "scheduled"
        assert fresh.result["public_result"]["state"] == "sent"
        assert fresh.result["public_result"]["message_id"] == sent.message_id
    finally:
        publisher.close()


@pytest.mark.asyncio
async def test_sent_without_message_id_is_not_resent_or_edited(stack):
    """A sent marker without a message id is reported, never re-sent."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-sent-no-id")
    publisher = ShopVoteStore(stack.path)
    try:
        assert publisher.claim_public_result(
            vote.vote_id, token="publisher", now=NOW) is not None
        assert publisher.complete_public_result(
            vote.vote_id, token="publisher", message_id=None, now=NOW) is True
        before = len([c for c in stack.bot.calls if c[0] == "send"])
        report = await stack.lifecycle.recover_stale(limit=10)
        after = len([c for c in stack.bot.calls if c[0] == "send"])
        assert vote.vote_id in report["periodic_pending"]
        assert after == before
        assert stack.bot.edits == []
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "scheduled"
        assert fresh.result["public_result"]["state"] == "sent"
        assert fresh.result["public_result"].get("message_id") is None
    finally:
        publisher.close()


@pytest.mark.asyncio
async def test_publisher_during_directive_creation_edits_one_message(
        stack, monkeypatch):
    """A pending send during directive creation ends with one edit, no dup."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-publisher-race")
    publisher = ShopVoteStore(stack.path)
    publisher_lifecycle = ShopVoteLifecycle(
        store=publisher, orders=stack.lifecycle._orders, bot=stack.bot,
        grants=ActionGrantsVotePort(stack.db), db=stack.db,
        now_fn=lambda: NOW)
    real_create = md.create_directive

    async def _create_after_publish(db, **kwargs):
        await publisher_lifecycle.publish_pending_results(limit=10)
        return await real_create(db, **kwargs)

    try:
        monkeypatch.setattr(md, "create_directive", _create_after_publish)
        report = await stack.lifecycle.recover_stale(limit=10)
        assert vote.vote_id in report["periodic_pending"]
        sends = [c for c in stack.bot.calls if c[0] == "send"]
        assert len(sends) == 1
        assert "выполняется" in str(sends[0][1].get("text", "")).lower()
        assert len(stack.bot.edits) == 1
        assert "запланировано" in str(stack.bot.edits[0]["text"])
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "scheduled"
        assert fresh.result["public_result"]["state"] == "sent"
        assert fresh.result["public_result"].get("message_id") is not None
    finally:
        monkeypatch.undo()
        publisher.close()


@pytest.mark.asyncio
async def test_new_flow_crash_after_directive_before_terminal_recovers(stack):
    """Directive exists, vote still EXECUTING, final transition missing."""
    stack.vote_store._now = lambda: NOW
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-crash-before-terminal", capability="mute",
        duration=2 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    real_transition = stack.vote_store.transition

    def _fail_terminal(*args, **kwargs):
        if kwargs.get("state") == VOTE_EXECUTED:
            return False
        return real_transition(*args, **kwargs)

    stack.vote_store.transition = _fail_terminal
    try:
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 3, "no": 0}, NOW) is False
    finally:
        stack.vote_store.transition = real_transition
    executing = stack.vote_store.get(vote.vote_id)
    assert executing.state == VOTE_EXECUTING
    assert executing.result["effect_state"] == "pending"
    assert executing.result["effect_prepared_at"] == NOW
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1

    stack.lifecycle._now = lambda: NOW + 120
    report = await stack.lifecycle.recover_stale(limit=10)
    assert vote.vote_id in report["executing"]
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.state == VOTE_EXECUTED
    assert fresh.result["effect_state"] == "scheduled"
    assert fresh.result["public_result"]["state"] == "sent"
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert len([t for t in texts if "запланировано" in str(t)]) == 1
    # Restart after the repair does not duplicate the obligation/message.
    await stack.lifecycle.recover_stale(limit=10)
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert len([t for t in texts if "запланировано" in str(t)]) == 1


@pytest.mark.asyncio
async def test_terminal_pending_periodic_recovers_directive_and_result(stack):
    """A crash before directive creation is repaired exactly once."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-pending-recovery")
    report = await stack.lifecycle.recover_stale(limit=10)
    assert vote.vote_id in report["periodic_pending"]
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.result["effect_state"] == "scheduled"
    assert fresh.result["public_result"]["state"] == "sent"
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert len([t for t in texts if "запланировано" in str(t)]) == 1
    # A restart after the repair creates no second directive/message.
    await stack.lifecycle.recover_stale(limit=10)
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert len([t for t in texts if "запланировано" in str(t)]) == 1


@pytest.mark.asyncio
async def test_pending_periodic_recovery_is_single_under_concurrency(stack):
    """Concurrent workers converge on one directive and one public result."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-pending-concurrent")
    other = ShopVoteLifecycle(
        store=stack.vote_store, orders=stack.lifecycle._orders,
        bot=stack.bot, grants=ActionGrantsVotePort(stack.db), db=stack.db,
        now_fn=lambda: NOW)
    results = await asyncio.gather(
        stack.lifecycle._recover_pending_periodic(vote),
        other._recover_pending_periodic(vote),
        return_exceptions=True)
    assert any(result is True for result in results)
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.result["effect_state"] == "scheduled"
    assert fresh.result["public_result"]["state"] == "sent"
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert len([t for t in texts if "запланировано" in str(t)]) == 1
    await stack.lifecycle.recover_stale(limit=10)
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1


@pytest.mark.asyncio
async def test_terminal_pending_periodic_edits_already_sent_result_once(stack):
    """If the pending text was already sent, edit it; never send a second."""
    vote = await _seed_terminal_pending_periodic(
        stack, vote_id="periodic-pending-edited")
    fresh = stack.vote_store.get(vote.vote_id)
    payload = dict(fresh.result)
    payload["public_result"] = {
        "state": "sent", "message_id": 7777, "attempts": 1}
    assert stack.vote_store.transition(
        vote.vote_id, expected=(VOTE_EXECUTED,),
        state=VOTE_EXECUTED, result=payload)
    before = len([c for c in stack.bot.calls if c[0] == "send"])
    report = await stack.lifecycle.recover_stale(limit=10)
    assert vote.vote_id in report["periodic_pending"]
    after = len([c for c in stack.bot.calls if c[0] == "send"])
    assert after == before
    assert len(stack.bot.edits) == 1
    assert "запланировано" in str(stack.bot.edits[0]["text"])
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.result["effect_state"] == "scheduled"
    assert fresh.result["public_result"]["state"] == "sent"
    assert len(await md.list_by_order(stack.db.db, vote.order_id)) == 1


@pytest.mark.asyncio
async def test_periodic_schedule_failure_is_publicly_truthful(
        stack, monkeypatch):
    """A directive-create failure is never announced as scheduled."""
    async def _fail_create(db, **kwargs):
        return SimpleNamespace(ok=False, reason_code="store_error",
                               directive=None)

    monkeypatch.setattr(md, "create_directive", _fail_create)
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-fail", capability="mute",
        duration=2 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR, paid=True)
    assert await stack.lifecycle._apply_moderation(
        vote, {"approved": True, "yes": 3, "no": 0}, NOW) is True
    fresh = stack.vote_store.get(vote.vote_id)
    assert fresh.result["effect_state"] == "failed"
    texts = [c[1]["text"] for c in stack.bot.calls if c[0] == "send"]
    assert texts
    text = texts[-1]
    assert "Периодическое действие не удалось запланировать" in text
    assert "запланировано" not in text
    assert stack.store.get(vote.order_id).financial_state \
        is FinancialState.REFUND_ATTENTION


@pytest.mark.asyncio
async def test_idle_expiry_is_observed_and_does_not_reapply(stack):
    """M24/§15: natural expiry during idle is read from Telegram, not replayed."""
    stack.bot.seed_member(muted=True, until=NOW - HOUR)
    state = await moderation.read_moderation_state(
        stack.bot, chat_id=CHAT, user_id=TARGET, db=stack.db, now=NOW)
    assert state is not None
    # The raw Telegram row may still say restricted with a past until_date;
    # the canonical active predicate must treat it as expired.
    assert not (state.muted and not state.mute_indefinite
                and int(state.mute_until or 0) > NOW)
    # A new purchase after the old window is a new finite term from execution,
    # never a replay of the expired one.
    _, vote = await _make_vote(stack, vote_id="expired-no-reapply",
                               capability="mute", duration=HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW)
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert restrict[-1][1]["until_date"] == NOW + HOUR


@pytest.mark.asyncio
async def test_buyer_cannot_cancel_collectively_approved_moderation(stack):
    """M30: ordinary order cancel cannot undo an executed collective result."""
    stack.bot.seed_member()
    _, vote = await _make_vote(stack, vote_id="cancel-executed",
                               capability="mute", duration=HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    result = await stack.lifecycle.cancel(
        vote.vote_id, actor_user_id=BUYER, admin=False, reason="buyer_cancel")
    assert result.ok is False and result.reason == "not_cancellable"
    assert stack.vote_store.get(vote.vote_id).state == "executed"
    assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1

@pytest.mark.asyncio
async def test_periodic_transient_occurrence_does_not_kill_obligation(stack):
    """M28/§15: one transient Telegram failure must not lose the paid series."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-transient", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    runner = md.DirectiveRunner(stack.db, executor=executor,
                                clock=lambda: NOW,
                                settlement=worker.settle_directive)
    lifecycle_worker = ShopVoteLifecycleWorker(
        stack.lifecycle, now_fn=lambda: NOW)
    stack.bot.fail_restrict_once = True
    await runner.run_once(now=NOW + DAY)
    after_failure = await md.get_directive(stack.db.db, directive.directive_id)
    assert after_failure is not None
    assert after_failure.state == md.STATE_ACTIVE
    assert after_failure.next_due_at == NOW + 2 * DAY
    assert "_consecutive_failures" not in after_failure.limits
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    await lifecycle_worker.tick()
    assert stack.store.get(vote.order_id).status is OrderStatus.EXECUTING
    # The next occurrence still executes, exactly once, and delivers.
    await runner.run_once(now=NOW + 2 * DAY)
    restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
    assert len(restrict) == 1
    assert restrict[0][1]["until_date"] == NOW + 2 * DAY + 8 * HOUR
    assert stack.store.get(vote.order_id).status is OrderStatus.DELIVERED
    successful = await md.get_directive(stack.db.db, directive.directive_id)
    assert successful is not None and successful.last_error == ""
    assert "_consecutive_failures" not in successful.limits

@pytest.mark.asyncio
async def test_service_cancel_reaches_moderation_stop_and_future_deletes_stop(
        stack, monkeypatch):
    """M26 user path: service-cancel -> moderation effect -> stop_standing_rule."""
    from handlers import shop_panel as panel_handler
    from handlers import shop_service_cancel
    from services import shop_moderation_effect

    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="delete-cancel-user", capability="delete_new_messages",
        duration=DAY)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8201) is True

    cancelled = []
    fake_service = SimpleNamespace(orders=SimpleNamespace(
        list_by_user=stack.store.list_by_user,
        store=stack.store,
        cancel_active_session=lambda *a, **k: cancelled.append((a, k)),
    ))
    monkeypatch.setattr(panel_handler, "get_shop_panel_service",
                        lambda: fake_service)
    shop_moderation_effect.set_default_effect(
        shop_moderation_effect.build_moderation_effect(
            lifecycle=stack.lifecycle))

    answered = []

    async def _answer(text=None, show_alert=False):
        answered.append(text)

    message = SimpleNamespace(
        text="отмени удаление",
        from_user=SimpleNamespace(id=501),
        chat=SimpleNamespace(id=CHAT),
        answer=_answer,
    )
    plan = SimpleNamespace(service_id="moderation", service_action="cancel",
                           cancel_target=None)
    assert await shop_service_cancel.cancel_active_service(plan, message) is True
    assert answered  # a real user-visible answer was produced
    assert await stack.lifecycle.standing_rule_live(
        order_id=vote.order_id) is False
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8202) is False
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 8201})]
    assert cancelled  # existing order/session stop bookkeeping ran
    shop_moderation_effect.set_default_effect(None)

@pytest.mark.asyncio
async def test_panel_stop_button_reaches_moderation_effect(stack, monkeypatch):
    """M26 panel path: delivered moderation order is stoppable, not terminal."""
    from handlers import shop_panel as panel_handler
    from services import shop_moderation_effect

    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="delete-panel-stop", capability="delete_new_messages",
        duration=DAY)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    shop_moderation_effect.set_default_effect(
        shop_moderation_effect.build_moderation_effect(
            lifecycle=stack.lifecycle))
    cancelled = []
    fake_service = SimpleNamespace(orders=SimpleNamespace(
        list_by_user=stack.store.list_by_user,
        store=stack.store,
        cancel_active_session=lambda *a, **k: cancelled.append((a, k)),
    ))
    answers = []

    async def _answer(text=None, show_alert=False):
        answers.append(text)

    callback = SimpleNamespace(
        from_user=SimpleNamespace(id=BUYER),
        message=SimpleNamespace(chat=SimpleNamespace(id=CHAT),
                                message_id=900),
        bot=stack.bot,
        answer=_answer,
    )
    await panel_handler._handle_cancel_order(
        callback, fake_service, BUYER, CHAT, vote.order_id)
    assert await stack.lifecycle.standing_rule_live(
        order_id=vote.order_id) is False
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8301) is False
    assert cancelled
    shop_moderation_effect.set_default_effect(None)

@pytest.mark.asyncio
async def test_expired_standing_rule_never_deletes_before_worker_runs(stack):
    """MOD-ACCEPT-02: event path observes expires_at, not only a later worker."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="delete-expired-event", capability="delete_new_messages",
        duration=HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    rule = stack.vote_store.active_rules(CHAT, TARGET)[0]
    assert rule.expires_at == NOW + HOUR
    # Simulate an event delivered after expiry but before the expiry worker.
    stack.lifecycle._now = lambda: NOW + 2 * HOUR
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8401) is False
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []
    stored = stack.vote_store.rule(rule.rule_id)
    assert stored is not None and stored.state == "completed"
    # A restarted worker/lifecycle sees the same terminal rule and still does
    # not delete a later event.
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=8402) is False

async def _settlement_worker(stack):
    from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
    return ShopOrderExecuteWorker(
        store=stack.store,
        orders=getattr(stack.lifecycle._orders, "orders",
                       stack.lifecycle._orders),
        grants=ActionGrantsVotePort(stack.db), effects=ShopEffectRegistry(),
        db=stack.db, now_fn=lambda: datetime.datetime.fromtimestamp(
            NOW, tz=datetime.timezone.utc))


@pytest.mark.asyncio
async def test_periodic_repeated_runtime_error_terminates_and_not_delivered(
        stack):
    """MOD-ACCEPT-05: persistent failure must not look like healthy retry."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-permanent", capability="mute",
        duration=4 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    # A periodic obligation is not delivered just because its directive exists.
    assert stack.store.get(vote.order_id).status.value != "delivered"
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    runner = md.DirectiveRunner(stack.db, executor=executor,
                                clock=lambda: NOW,
                                settlement=worker.settle_directive)
    # The real reconcile tick runs before any occurrence and must not deliver.
    lifecycle_worker = ShopVoteLifecycleWorker(
        stack.lifecycle, now_fn=lambda: NOW)
    await lifecycle_worker.tick()
    assert stack.store.get(vote.order_id).status is OrderStatus.EXECUTING
    from aiogram.exceptions import TelegramBadRequest
    stack.bot.restrict_error = TelegramBadRequest(
        method=None, message="Bad Request: unexpected permanent rejection")
    await runner.run_once(now=NOW + DAY)
    await runner.run_once(now=NOW + 2 * DAY)
    after = await md.get_directive(stack.db.db, directive.directive_id)
    assert after is not None and after.state == md.STATE_FAILED
    assert after.last_error == "telegram_rejected"
    await lifecycle_worker.tick()
    order = stack.store.get(vote.order_id)
    assert order.status is not OrderStatus.DELIVERED
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []


@pytest.mark.asyncio
async def test_periodic_success_settles_delivered_exactly_once(stack,
                                                               monkeypatch):
    """M28 settlement: first real occurrence delivers; restart does not repeat."""
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-delivered", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    runner = md.DirectiveRunner(stack.db, executor=executor,
                                clock=lambda: NOW,
                                settlement=worker.settle_directive)
    lifecycle_worker = ShopVoteLifecycleWorker(
        stack.lifecycle, now_fn=lambda: NOW)
    await lifecycle_worker.tick()
    assert stack.store.get(vote.order_id).status is OrderStatus.EXECUTING
    await runner.run_once(now=NOW + DAY)
    first = stack.store.get(vote.order_id)
    assert first.status is OrderStatus.DELIVERED
    assert first.execution_ref.startswith("directive:")
    # A second settlement/reconcile tick must not re-deliver/refund.
    fresh = await md.get_directive(stack.db.db, directive.directive_id)
    await worker.settle_directive(fresh)
    await lifecycle_worker.tick()
    again = stack.store.get(vote.order_id)
    assert again.status is OrderStatus.DELIVERED
    assert again.version == first.version
    assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1

@pytest.mark.asyncio
async def test_periodic_real_forbidden_is_permanent_and_settles_free(stack):
    """MOD-ACCEPT-05/07: a permanent Telegram refusal settles free honestly;
    bot-rights loss is transient and retried (see recovery test below)."""
    from aiogram.exceptions import TelegramBadRequest

    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-real-forbidden", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    stack.bot.restrict_error = TelegramBadRequest(
        method=None, message="Bad Request: unexpected permanent rejection")
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    await md.DirectiveRunner(
        stack.db, executor=executor, clock=lambda: NOW).run_once(
            now=NOW + DAY)
    after = await md.get_directive(stack.db.db, directive.directive_id)
    assert after is not None and after.state == md.STATE_FAILED
    assert after.last_error == "telegram_rejected"
    # Actual shop-worker settlement, not a direct lifecycle call.
    settled = await worker.settle_task_orders()
    assert vote.order_id in settled
    order = stack.store.get(vote.order_id)
    assert order.status in (OrderStatus.FAILED, OrderStatus.CANCELLED)
    assert order.status is not OrderStatus.DELIVERED
    assert order.payment is None  # free order: no fictional refund
    assert await worker.settle_task_orders() == []


@pytest.mark.asyncio
async def test_paid_periodic_permanent_refusal_refunds_once(stack):
    """MOD-ACCEPT-08: actual shop-worker settlement refunds a paid order once."""
    from aiogram.exceptions import TelegramBadRequest

    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-paid-refund", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR, paid=True)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    stack.bot.restrict_error = TelegramBadRequest(
        method=None, message="Bad Request: unexpected permanent rejection")
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    await md.DirectiveRunner(
        stack.db, executor=executor, clock=lambda: NOW).run_once(
            now=NOW + DAY)
    after = await md.get_directive(stack.db.db, directive.directive_id)
    assert after is not None and after.state == md.STATE_FAILED
    before = stack.store.get(vote.order_id)
    assert before.status is OrderStatus.EXECUTING, before.status
    settled = await worker.settle_task_orders()
    assert vote.order_id in settled, settled
    order = stack.store.get(vote.order_id)
    assert order.status is OrderStatus.FAILED
    assert order.refund is not None
    refund_version = order.version
    refund_id = order.refund.refund_id
    # Repeated settlement/tick is idempotent: no second refund, no delivery.
    assert await worker.settle_task_orders() == []
    again = stack.store.get(vote.order_id)
    assert again.status is OrderStatus.FAILED
    assert again.version == refund_version
    assert again.refund is not None and again.refund.refund_id == refund_id
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []


@pytest.mark.asyncio
async def test_periodic_bot_rights_loss_retries_and_recovers(stack):
    """Transient bot-rights loss schedules a retry and completes on recovery."""
    from aiogram.exceptions import TelegramForbiddenError

    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-rights-recover", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    worker = await _settlement_worker(stack)
    runner = md.DirectiveRunner(stack.db, executor=executor,
                                clock=lambda: NOW,
                                settlement=worker.settle_directive)
    stack.bot.restrict_error = TelegramForbiddenError(
        method=None, message="Forbidden: bot is not an administrator")
    await runner.run_once(now=NOW + DAY)
    retry_row = await md.get_directive(stack.db.db, directive.directive_id)
    assert retry_row is not None and retry_row.state == md.STATE_ACTIVE
    assert retry_row.next_due_at is not None
    assert NOW + DAY < int(retry_row.next_due_at) < NOW + 2 * DAY
    step = await md.get_step(
        stack.db.db, directive.directive_id,
        revision=directive.revision, occurrence=0, step_index=0)
    assert step is not None and step["state"] == md.STEP_SKIPPED
    assert stack.store.get(vote.order_id).status is not OrderStatus.DELIVERED

    stack.bot.restrict_error = None
    await runner.run_once(now=int(retry_row.next_due_at))
    fresh = await md.get_directive(stack.db.db, directive.directive_id)
    assert fresh is not None and fresh.state in (
        md.STATE_ACTIVE, md.STATE_COMPLETED)
    assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1
    order = stack.store.get(vote.order_id)
    assert order.status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_periodic_protected_target_is_permanent_honest_failure(
        stack, monkeypatch):
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="periodic-protected", capability="mute",
        duration=3 * DAY, schedule={"kind": "interval", "every": DAY},
        effect_duration_seconds=8 * HOUR)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    directive = (await md.list_by_order(stack.db.db, vote.order_id))[0]

    async def _protected(*_args, **_kwargs):
        return moderation.TargetFacts(False, "target_protected")

    monkeypatch.setattr(moderation, "verify_target", _protected)
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW)
    await md.DirectiveRunner(
        stack.db, executor=executor, clock=lambda: NOW).run_once(
            now=NOW + DAY)
    after = await md.get_directive(stack.db.db, directive.directive_id)
    assert after is not None and after.state == md.STATE_FAILED
    assert after.last_error == "target_protected"
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []


@pytest.mark.asyncio
async def test_renewal_protected_target_is_permanent_honest_failure(
        stack, monkeypatch):
    stack.bot.seed_member()
    await _seed_mute_effect(stack, operation="seed-protected-renewal",
                            duration=400 * DAY)
    active = await md.list_directives(
        stack.db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE,))
    renewal = next(d for d in active
                   if str((d.targets or {}).get("kind") or "")
                   == "moderation_renewal")

    async def _protected(*_args, **_kwargs):
        return moderation.TargetFacts(False, "target_protected")

    monkeypatch.setattr(moderation, "verify_target", _protected)
    executor = md.build_tool_executor(None, stack.bot, db=stack.db,
                                      now_fn=lambda: NOW + 366 * DAY)
    await md.DirectiveRunner(
        stack.db, executor=executor, clock=lambda: NOW + 366 * DAY).run_once(
            now=NOW + 366 * DAY)
    after = await md.get_directive(stack.db.db, renewal.directive_id)
    assert after is not None and after.state == md.STATE_FAILED
    assert after.last_error == "target_protected"
    # Only the initial seed application called Telegram; no renewal call.
    assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1
