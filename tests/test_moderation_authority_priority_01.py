"""MODERATION-AUTHORITY-PRIORITY-01 — priority over manual admin changes.

Owner directive 2026-12-16: the default-ON setting «Приоритет над
администраторами» keeps authorized durable moderation obligations authoritative
over manual Telegram admin changes; OFF keeps the previous external-admin-lift
cancellation semantics.  Uses the real Dispatcher/join handler/obligation
runner/virtual Telegram stand.
"""
from __future__ import annotations

import datetime

import pytest

from services import managed_directives as md
from services import moderation_deferred
from services import shop_config
from services.shop_catalog import (
    MappingSettings, PRODUCT_SPECS, ProductKey, ShopCatalog)
from tests.support import vote_simulation as sim
from tests.test_p0_moderation_reentry_join_01 import (
    _admin_lift_event,
    _cancel_audit_row,
    _feed_update,
    _new_members_message,
    _setup_join_runtime,
    _teardown_join_runtime,
)
from tests.test_systemic_moderation_membership_01 import (
    _active_guards,
    _make_stack,
    _open_and_approve,
)


class _Settings:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


def _member_left(stack):
    return stack.session._member(sim.DEFAULT_TARGET, status="left")


def _member_member(stack):
    return stack.session._member(sim.DEFAULT_TARGET, status="member")


async def _priority_off(monkeypatch):
    async def _off(chat_id):
        return False
    monkeypatch.setattr(shop_config, "admin_authority_priority", _off)


@pytest.mark.asyncio
async def test_default_on_restores_ban_after_external_admin_unban(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        assert str((guard.targets or {}).get("deferred_reason") or "") in (
            "applied_guard", "applied_absent_guard",
            "reconciled_applied_guard")
        bans_before = len(stack.session.banned)
        orders_before = len(stack.orders.store.list_all())
        votes_before = len(stack.vote_store.list_for_order(order.order_id))
        old = stack.session._member(sim.DEFAULT_TARGET, status="kicked")
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        new = stack.session._member(sim.DEFAULT_TARGET, status="left")
        dp = await _setup_join_runtime(stack)
        stack.clock["now"] += 5
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9301, chat_member=_admin_lift_event(
                old=old, new=new, at=int(stack.clock["now"])))
        # An absent target cannot be proven banned by the simulator's Bot API
        # response; the runner attempts the authorized ban and keeps the
        # durable applied guard active until the real return.
        assert stack.session.members[sim.DEFAULT_TARGET] == "left"
        assert len(stack.session.banned) == bans_before + 1
        active = await md.get_directive(stack.db, guard.directive_id)
        assert active is not None and active.state == md.STATE_ACTIVE
        stack.session.join_chat(sim.DEFAULT_TARGET)
        stack.clock["now"] += 5
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9302, chat_member=_admin_lift_event(
                old=_member_left(stack), new=_member_member(stack),
                at=int(stack.clock["now"])))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == bans_before + 2
        # Only the same authorized guardian remains; no new order/vote/payment.
        from services import obligations_admin
        active_services, note = await obligations_admin.list_obligations(
            stack.db, chat_id=sim.DEFAULT_CHAT, include_global=True)
        assert note == ""
        assert any(
            entry.order_id == order.order_id and entry.live
            for entry in active_services)
        assert len(stack.orders.store.list_all()) == orders_before
        assert len(stack.vote_store.list_for_order(order.order_id)) \
            == votes_before
        assert stack.shop_store.balance_xtr() == 0
        # Own restoration event never re-triggers a second native ban.
        current = stack.session._member(sim.DEFAULT_TARGET, status="kicked")
        own_event = _admin_lift_event(
            old=new, new=current, at=int(stack.clock["now"]),
            actor_id=int(stack.bot.id))
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=int(stack.bot.id),
            old_member=new, new_member=current,
            now=int(stack.clock["now"]), bot=stack.bot)
        assert len(stack.session.banned) == bans_before + 2
        assert own_event is not None
    finally:
        await _teardown_join_runtime()
        await stack.close()


@pytest.mark.asyncio
async def test_default_on_restores_indefinite_mute_after_admin_lift(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        calls = len(stack.session.restricted)
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=int(stack.clock["now"]) + 5,
            bot=stack.bot)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
        assert len(stack.session.restricted) == calls + 1
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_default_on_restores_shortened_finite_term(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        # An admin shortens the term by 20 minutes; Telegram reports the new
        # restricted state with a different until_date (still restricted).
        shorter_end = original_end - 1200
        stack.session.member_until[sim.DEFAULT_TARGET] = shorter_end
        new = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        calls = len(stack.session.restricted)
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=int(stack.clock["now"]) + 5,
            bot=stack.bot)
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert len(stack.session.restricted) == calls + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_default_on_restores_partial_media_admin_change(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(
            stack, capability="media_restrict", duration=3600,
            indefinite=False)
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        perms["can_send_photos"] = True
        new = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        calls = len(stack.session.restricted)
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=int(stack.clock["now"]) + 5,
            bot=stack.bot)
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        assert perms["can_send_photos"] is False
        assert perms["can_send_messages"] is True
        assert len(stack.session.restricted) == calls + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_accepts_shortened_term_and_cancels_obligation(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        shorter_end = original_end - 1200
        stack.session.member_until[sim.DEFAULT_TARGET] = shorter_end
        new = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        cancelled = await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=int(stack.clock["now"]) + 5,
            bot=stack.bot)
        assert cancelled == 1
        directive = await md.get_directive(stack.db, guard.directive_id)
        assert directive is not None and directive.state == md.STATE_CANCELLED
        audit = await _cancel_audit_row(stack, guard.directive_id)
        assert audit is not None and audit["reason"] == "external_admin_change"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == shorter_end
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == shorter_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_startup_reconcile_restores_active_ban_after_offline_unban(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        bans_before = len(stack.session.banned)
        # Admin unban happened while the bot was down: target is absent and
        # membership state no longer matches the active applied obligation.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        # The real obligation runner attempts the approved ban once through
        # the normal run (the simulator does not persist a ban for an absent
        # target, but the real Telegram call is made and the obligation
        # survives).  Repeating the reconciliation tick does not spam calls.
        directive = await md.get_directive(stack.db, guard.directive_id)
        assert directive is not None and directive.state == md.STATE_ACTIVE
        assert len(stack.session.banned) == bans_before + 1
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 35)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 40)
        assert len(stack.session.banned) == bans_before + 1
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="return-after-admin-unban",
            now=int(stack.clock["now"]) + 50)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == bans_before + 2
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_startup_reconcile_restores_present_mute_after_offline_lift(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        # Admin lifted the mute while the bot was down; the target is present.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_setting_supports_global_default_and_chat_override(monkeypatch):
    async def reader(chat_id):
        if int(chat_id) == sim.DEFAULT_CHAT:
            return {"overrides": {
                shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY: True
            }}, "u", True
        if int(chat_id) == -1000000000002:
            return {"overrides": {}}, "u", True
        return {}, None, False

    # Global absent -> default ON.
    resolver = shop_config.ShopConfigResolver(
        settings=_Settings(), chat_params_reader=reader)
    monkeypatch.setattr(shop_config, "_resolver", resolver)
    assert await shop_config.admin_authority_priority(sim.DEFAULT_CHAT) \
        is True
    assert await shop_config.admin_authority_priority(-1000000000002) is True
    assert await shop_config.admin_authority_priority(-1000000000003) is True

    # Global OFF, chat override ON wins; chat without override inherits OFF.
    resolver_off = shop_config.ShopConfigResolver(
        settings=_Settings({
            shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY: False}),
        chat_params_reader=reader)
    monkeypatch.setattr(shop_config, "_resolver", resolver_off)
    assert await shop_config.admin_authority_priority(sim.DEFAULT_CHAT) \
        is True
    assert await shop_config.admin_authority_priority(-1000000000002) \
        is False


def test_authority_priority_acl_and_write_plan_supports_both_scopes():
    from services import access as access_srv
    from web.api import shop as shop_api

    matrix = access_srv.default_matrix(
        shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY)
    assert matrix == {"view_roles": [], "edit_roles": []}
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    catalog = ShopCatalog(settings=MappingSettings({}))
    body = shop_api.CatalogUpdateRequest(authority_priority=False,
                                         mode="set")
    for chat_id in (None, sim.DEFAULT_CHAT):
        items, removed = shop_api._pricing_write_plan(
            spec, body, chat_id=chat_id, catalog=catalog)
        assert (shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY,
                False) in [(key, value) for key, value, _cat in items]
        assert shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY \
            not in removed


@pytest.mark.asyncio
async def test_setting_change_triggers_existing_reconcile(tmp_path, monkeypatch):
    """Saving the priority setting immediately runs the existing reconciliation."""
    from handlers import shop_votes
    from web.api import shop as shop_api

    stack = await _make_stack(tmp_path)
    monkeypatch.setattr(shop_votes, "get_shop_lifecycle", lambda: stack.lifecycle)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        # Simulate an offline admin lift while the target is present.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        # Turning priority OFF does not run a restoration over the admin's
        # accepted state; enabling/keeping ON reconciles immediately.
        await shop_api._reconcile_moderation_priority(
            sim.DEFAULT_CHAT, enabled=False)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        await shop_api._reconcile_moderation_priority(
            sim.DEFAULT_CHAT, enabled=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_extra_admin_restriction_is_preserved_until_admin_removes_it(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(
            stack, capability="media_restrict", duration=3600,
            indefinite=False)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        # Administrator independently adds a full mute over the active media
        # obligation.  Priority must not lift that stronger extra restriction.
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        perms["can_send_messages"] = False
        for name in (
                "can_send_audios", "can_send_documents", "can_send_photos",
                "can_send_videos", "can_send_video_notes",
                "can_send_voice_notes", "can_send_other_messages"):
            perms[name] = False
        stack.session.member_until[sim.DEFAULT_TARGET] = original_end
        new_muted = stack.session._member(
            sim.DEFAULT_TARGET, status="restricted")
        calls = len(stack.session.restricted)
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new_muted,
            now=int(stack.clock["now"]) + 5, bot=stack.bot)
        assert len(stack.session.restricted) == calls
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE

        # The admin then removes their mute entirely; the active media
        # obligation is restored without touching text permission.
        old_unmute = stack.session._member(
            sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new_member = stack.session._member(
            sim.DEFAULT_TARGET, status="member")
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old_unmute, new_member=new_member,
            now=int(stack.clock["now"]) + 10, bot=stack.bot)
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        assert perms["can_send_messages"] is True
        assert perms["can_send_photos"] is False
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert len(stack.session.restricted) == calls + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_restore_survives_temporary_bot_rights_loss(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        stack.session.bot_can_restrict = False
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new,
            now=int(stack.clock["now"]) + 5, bot=stack.bot)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        guards = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        assert guards and guards[0].state == md.STATE_ACTIVE
        stack.session.bot_can_restrict = True
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_authorized_vote_unban_retires_priority_obligation(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        _order, unban_vote = await _open_and_approve(
            stack, capability="unban", duration=None, indefinite=False)
        assert unban_vote.result.get("effect_state") == "applied"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        assert stack.session.members[sim.DEFAULT_TARGET] != "kicked"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_service_cancel_retires_priority_obligation(tmp_path):
    from services import obligations_admin

    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        result = await obligations_admin.cancel_obligation(
            stack.db, directive_id=guard.directive_id,
            actor_user_id=sim.DEFAULT_BUYER, actor_source="admin",
            expected_generation=guard.generation,
            now=int(stack.clock["now"]) + 5)
        assert result.ok, result.reason
        cancelled = await md.get_directive(stack.db, guard.directive_id)
        assert cancelled is not None
        assert cancelled.state == md.STATE_CANCELLED
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        assert stack.session.members[sim.DEFAULT_TARGET] == "left"
        assert len(stack.session.banned) == 1
    finally:
        await stack.close()


def test_authority_priority_reset_is_chat_only_and_independent():
    from fastapi import HTTPException

    from web.api import shop as shop_api

    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    catalog = ShopCatalog(settings=MappingSettings({}))
    reset_body = shop_api.CatalogUpdateRequest(
        authority_priority_reset=True)
    items, removed = shop_api._pricing_write_plan(
        spec, reset_body, chat_id=sim.DEFAULT_CHAT, catalog=catalog)
    assert items == []
    assert removed == [shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY]
    with pytest.raises(HTTPException) as exc:
        shop_api._pricing_write_plan(
            spec, reset_body, chat_id=None, catalog=catalog)
    assert exc.value.status_code == 422
    # Setting and reset cannot be sent as one ambiguous request.
    with pytest.raises(HTTPException):
        shop_api._pricing_write_plan(
            spec, shop_api.CatalogUpdateRequest(
                authority_priority=True, authority_priority_reset=True),
            chat_id=sim.DEFAULT_CHAT, catalog=catalog)
    # Combined price-reset flags must be rejected before deleting prices.
    for extra in ({"mode": "inherit"}, {"reset": True},
                  {"enabled": False}, {"price_xtr": 0}):
        with pytest.raises(HTTPException) as exc:
            shop_api._pricing_write_plan(
                spec, shop_api.CatalogUpdateRequest(
                    authority_priority_reset=True, **extra),
                chat_id=sim.DEFAULT_CHAT, catalog=catalog)
        assert exc.value.status_code == 422


def test_admin_web_priority_setting_global_chat_payload_save_reset(monkeypatch):
    from tests import test_shop_web as web
    from services.shop_catalog import MappingSettings
    from services.shop_config import ShopConfigResolver

    cache = web._Cache()
    cache.pg_available = True
    cache.pg = None
    base_values = {
        "shop.pricing.migration_2026_12_05": {
            "state": "applied", "version": 1, "blocked_products": []},
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"}],
        "shop.products.avatar.tiers": [
            {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"}],
        "shop.products.moderation.price_xtr": 3,
        "shop.products.personality_vote.price_xtr": 4,
    }

    class _LiveSettings:
        def get(self, key, default=None):
            if key in cache.values:
                return cache.values.get(key)
            return base_values.get(key, default)

    overrides_store: dict[int, dict] = {}

    async def reader(chat_id):
        row = overrides_store.get(int(chat_id))
        if row is None:
            return {"overrides": {}}, None, True
        return {"overrides": dict(row["overrides"])}, row["updated_at"], True

    class _ParamsCache:
        async def get_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else {
                "overrides": {}}

        async def invalidate_chat(self, chat_id):
            return True

        def peek_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else None

    async def set_chat_params(chat_id, params, **kwargs):
        overrides = dict((params or {}).get("overrides") or {})
        overrides_store[int(chat_id)] = {
            "overrides": overrides, "updated_at": "chat-rev-1"}
        return {"overrides": overrides, "updated_at": "chat-rev-1"}

    monkeypatch.setattr("services.chat_params.get_chat_params_cache",
                        lambda: _ParamsCache())
    monkeypatch.setattr("services.chat_params.set_chat_params",
                        set_chat_params)
    monkeypatch.setattr("handlers.shop_votes.get_shop_lifecycle",
                        lambda: None)
    resolver = ShopConfigResolver(
        settings=_LiveSettings(), chat_params_reader=reader)
    monkeypatch.setattr(shop_config, "_resolver", resolver)
    h = web._Harness(catalog=resolver.catalog_for(resolver.scope_global()))
    h.service.resolver = resolver
    key = shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY

    def moderation_meta(client, chat_id):
        resp = client.get(
            "/api/shop/admin/overview",
            headers=web.headers(web.ADMIN_ID, chat_id=chat_id))
        assert resp.status_code == 200, resp.text
        product = {p["key"]: p for p in resp.json()["products"]}[
            "moderation"]
        return product["moderation"]

    with web._admin_client(monkeypatch, h, cache) as client:
        # Default ON globally and inherited by chat; independent from
        # allow_admin_moderation which remains OFF by default.
        global_meta = moderation_meta(client, None)
        assert global_meta["authority_priority"] is True
        assert global_meta["can_edit_authority_priority"] is True
        assert global_meta["allow_admin_moderation"] is False
        chat_meta = moderation_meta(client, web.CHAT_ID)
        assert chat_meta["authority_priority"] is True
        assert chat_meta["authority_priority_inherited"] is True
        assert chat_meta["allow_admin_moderation"] is False

        # Chat override OFF persists and reopens; unrelated allow-admin
        # switch stays untouched.
        saved = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, web.CHAT_ID),
            json={"authority_priority": False})
        assert saved.status_code == 200, saved.text
        assert overrides_store[web.CHAT_ID]["overrides"].get(key) is False
        assert "shop.moderation.allow_admin_moderation" not in \
            overrides_store[web.CHAT_ID]["overrides"]
        chat_meta = moderation_meta(client, web.CHAT_ID)
        assert chat_meta["authority_priority"] is False
        assert chat_meta["authority_priority_inherited"] is False
        assert moderation_meta(client, None)["authority_priority"] is True

        # Removing the chat override inherits the global value again.
        reset = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, web.CHAT_ID),
            json={"authority_priority_reset": True})
        assert reset.status_code == 200, reset.text
        assert key not in overrides_store[web.CHAT_ID]["overrides"]
        chat_meta = moderation_meta(client, web.CHAT_ID)
        assert chat_meta["authority_priority"] is True
        assert chat_meta["authority_priority_inherited"] is True

        # Global OFF affects inheriting chats; an explicit chat override ON
        # still wins independently.
        global_save = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, None),
            json={"authority_priority": False})
        assert global_save.status_code == 200, global_save.text
        assert cache.values.get(key) is False
        assert moderation_meta(client, None)["authority_priority"] is False
        chat_meta = moderation_meta(client, web.CHAT_ID)
        assert chat_meta["authority_priority"] is False
        assert chat_meta["authority_priority_inherited"] is True
        chat_on = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, web.CHAT_ID),
            json={"authority_priority": True})
        assert chat_on.status_code == 200, chat_on.text
        chat_meta = moderation_meta(client, web.CHAT_ID)
        assert chat_meta["authority_priority"] is True
        assert chat_meta["authority_priority_inherited"] is False

        # Global cannot be reset to inheritance; both actions are exclusive.
        bad_global = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, None),
            json={"authority_priority_reset": True})
        assert bad_global.status_code == 422
        bad_both = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=web.headers(web.ADMIN_ID, web.CHAT_ID),
            json={"authority_priority": False,
                  "authority_priority_reset": True})
        assert bad_both.status_code == 422


@pytest.mark.asyncio
async def test_priority_restore_respects_provider_retry_after(tmp_path):
    from aiogram.exceptions import TelegramRetryAfter

    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        original_make = stack.session.make_request
        restrict_attempts = {"n": 0}

        async def flood_once(bot, method, timeout=None):
            if type(method).__name__ == "RestrictChatMember":
                restrict_attempts["n"] += 1
                if restrict_attempts["n"] == 1:
                    raise TelegramRetryAfter(
                        method=method, message="Too Many Requests",
                        retry_after=180)
            return await original_make(bot, method, timeout=timeout)

        stack.session.make_request = flood_once
        now = int(stack.clock["now"]) + 5
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=now, bot=stack.bot)
        # Provider delay was honored: no false success, obligation stays
        # active and scheduled for retry instead of failing or spamming.
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        directive = await md.get_directive(stack.db, guard.directive_id)
        assert directive is not None and directive.state == md.STATE_ACTIVE
        assert int(directive.next_due_at or 0) >= now + 180
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 30)
        assert restrict_attempts["n"] == 1
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        # After the Retry-After instant the existing reconciliation recovers.
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 200)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert stack.session.member_permissions[sim.DEFAULT_TARGET][
            "can_send_messages"] is False
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restore_does_not_extend_authorized_term_when_admin_extends(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.member_until[sim.DEFAULT_TARGET] = original_end + 7200
        new = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new, now=int(stack.clock["now"]) + 5,
            bot=stack.bot)
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("chat_filter", [None, sim.DEFAULT_CHAT])
async def test_priority_off_reconcile_accepts_manual_lift_without_restore(
        tmp_path, monkeypatch, chat_filter):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        # Administrator lifted the mute while bot was offline / event missed.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        calls = len(stack.session.restricted)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30,
            chat_id=chat_filter)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.restricted) == calls
        directive = await md.get_directive(stack.db, guard.directive_id)
        assert directive is not None
        assert directive.state == md.STATE_CANCELLED
        assert directive.reason == "external_admin_change"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_global_enable_reconcile_respects_chat_override_off(
        tmp_path, monkeypatch):
    monkeypatch.setattr(shop_config, "_resolver", shop_config.ShopConfigResolver(
        settings=_Settings(),  # global default ON
        chat_params_reader=_chat_override_reader(
            {sim.DEFAULT_CHAT: False})))
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        calls = len(stack.session.restricted)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30,
            chat_id=None)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.restricted) == calls
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_CANCELLED
    finally:
        await stack.close()


def _chat_override_reader(overrides_by_chat):
    async def reader(chat_id):
        cid = int(chat_id)
        if cid in overrides_by_chat:
            return {"overrides": {
                shop_config.MODERATION_AUTHORITY_PRIORITY_SETTING_KEY:
                    bool(overrides_by_chat[cid])}}, "u", True
        if cid == sim.DEFAULT_CHAT:
            return {"overrides": {}}, "u", True
        return {"overrides": {}}, "u", True
    return reader


@pytest.mark.asyncio
async def test_priority_off_stale_event_does_not_cancel_matching_live_state(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stale_new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        # Stale/reordered lift event while live Telegram state still proves
        # the obligation is satisfied: no cancellation.
        cancelled = await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=stale_new,
            now=int(stack.clock["now"]) + 5, bot=stack.bot)
        assert cancelled == 0
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        # A real live lift still wins under OFF.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        cancelled = await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=stale_new,
            now=int(stack.clock["now"]) + 10, bot=stack.bot)
        assert cancelled == 1
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_indefinite_ban_absent_is_migrated_and_attempted(
        tmp_path):
    import json

    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guard = _active_guards(active)[0]
        conn = getattr(stack.db, "db", stack.db)
        targets = dict(guard.targets)
        targets["kind"] = "moderation_indefinite"
        now = int(stack.clock["now"])
        await conn.execute(
            "DELETE FROM action_directives WHERE directive_id=?",
            (guard.directive_id,))
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, owner_user_id, chat_id, scope_key, source_kind, "
            "state, trigger_json, steps_json, targets_json, grant_id, "
            "grant_generation, order_id, revision, generation, created_at, "
            "updated_at, idempotency_key, indefinite) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("legacy-ban-indef", guard.owner_user_id, guard.chat_id,
             guard.scope_key, guard.source_kind, "active",
             json.dumps({"kind": "event",
                         "event": f"moderation-indefinite:{vote.vote_id}"}),
             json.dumps([{"action": "moderation"}]), json.dumps(targets),
             guard.grant_id, guard.grant_generation, guard.order_id, 1, 1,
             now, now, "legacy-ban-indef-key", 1))
        await conn.commit()
        # Administrator unban happened while bot was offline: target left.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        bans_before = len(stack.session.banned)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 30)
        legacy = await md.get_directive(stack.db, "legacy-ban-indef")
        assert legacy is not None and legacy.state == md.STATE_CANCELLED
        migrated = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        assert migrated, "legacy absent ban must migrate to a canonical guard"
        assert str((migrated[0].targets or {}).get("deferred_reason")
                   or "") == "legacy_join_guard"
        assert len(stack.session.banned) == bans_before + 1
        # One attempt per revision; repeated reconcile does not spam.
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 35)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 40)
        assert len(stack.session.banned) == bans_before + 1
        # Returning applies the original indefinite ban through the guard.
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET,
            event_key="legacy-ban-return", now=now + 50)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_absent_applied_ban_reconcile_and_join_retire(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        bans_before = len(stack.session.banned)
        # Manual admin unban happened while bot was offline: target left.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        directive = await md.get_directive(stack.db, guard.directive_id)
        assert directive is not None
        assert directive.state == md.STATE_CANCELLED
        assert directive.reason == "external_admin_change"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        # Returning must not re-apply the retired ban.
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="off-ban-return",
            now=int(stack.clock["now"]) + 40)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.banned) == bans_before
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_join_trigger_retires_applied_ban_without_reban(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        bans_before = len(stack.session.banned)
        # Admin unban is missed and the participant rejoins before the
        # periodic reconciliation tick; join trigger must accept OFF state.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="off-ban-direct-return",
            now=int(stack.clock["now"]) + 40)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.banned) == bans_before
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_legacy_absent_ban_retires_without_migration(
        tmp_path, monkeypatch):
    import json

    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guard = _active_guards(active)[0]
        conn = getattr(stack.db, "db", stack.db)
        targets = dict(guard.targets)
        targets["kind"] = "moderation_indefinite"
        now = int(stack.clock["now"])
        await conn.execute(
            "DELETE FROM action_directives WHERE directive_id=?",
            (guard.directive_id,))
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, owner_user_id, chat_id, scope_key, source_kind, "
            "state, trigger_json, steps_json, targets_json, grant_id, "
            "grant_generation, order_id, revision, generation, created_at, "
            "updated_at, idempotency_key, indefinite) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("legacy-ban-off", guard.owner_user_id, guard.chat_id,
             guard.scope_key, guard.source_kind, "active",
             json.dumps({"kind": "event",
                         "event": f"moderation-indefinite:{vote.vote_id}"}),
             json.dumps([{"action": "moderation"}]), json.dumps(targets),
             guard.grant_id, guard.grant_generation, guard.order_id, 1, 1,
             now, now, "legacy-ban-off-key", 1))
        await conn.commit()
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=now + 30)
        legacy = await md.get_directive(stack.db, "legacy-ban-off")
        assert legacy is not None and legacy.state == md.STATE_CANCELLED
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_missed_exit_return_preserves_and_restores_mute(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        # Real voluntary leave event records absence; restart then return
        # while offline (no join event) -> §6 preservation under OFF.
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        stack = await sim.restart(stack)
        stack.clock["now"] += 60
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]))
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_event_lift_with_live_absent_cancels_mute(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        new_member = stack.session._member(sim.DEFAULT_TARGET, status="member")
        # Event proves admin lifted the mute; target then left before the live
        # read, so live state is absent (not matching). The event proof wins.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        cancelled = await moderation_deferred.observe_external_admin_change(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, actor_user_id=9001,
            old_member=old, new_member=new_member,
            now=int(stack.clock["now"]) + 5, bot=stack.bot)
        assert cancelled == 1
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_priority_off_delayed_new_chat_members_preserves_live_ban(
        tmp_path, monkeypatch):
    await _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        await _open_and_approve(stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        bans_before = len(stack.session.banned)
        dp = await _setup_join_runtime(stack)
        stack.clock["now"] += 10
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        # Delayed service message for the original join after confirmed ban:
        # live Telegram state is still kicked, so the guard must survive and
        # must not issue another ban.
        await _feed_update(
            dp, stack, 9401,
            message=_new_members_message(
                at=int(stack.clock["now"]), mid=556001))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == bans_before
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_ACTIVE
        # A real manual unban followed by return under OFF is accepted and
        # retires the obligation without re-banning.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="off-real-return",
            now=int(stack.clock["now"]) + 20)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.banned) == bans_before
        assert (await md.get_directive(
            stack.db, guard.directive_id)).state == md.STATE_CANCELLED
    finally:
        await _teardown_join_runtime()
        await stack.close()
