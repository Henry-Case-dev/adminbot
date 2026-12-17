"""Unit-level proof of the mutable virtual Telegram state.

These tests do not involve the bot's handlers: they operate the same real
``aiogram.Bot``/session boundary and read the virtual chat state back through
``get_chat_member``, poll snapshots and pin queries.  Each run writes a durable
event log under ``WorkspaceData/evidence/virtual-telegram-sim``.
"""
from __future__ import annotations

import pytest
from aiogram import Bot
from aiogram.types import ChatPermissions

from tests.support.virtual_telegram_log import load_run, start_run
from tests.support.virtual_telegram_sim import (
    BOT_TOKEN,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    FakeTelegramSession,
    UnsupportedTelegramMethod,
    VirtualParticipant,
    compose_participants,
)

NOW = 1_800_000_000


def _session(**kwargs) -> FakeTelegramSession:
    params = dict(chat_id=DEFAULT_CHAT, owner_id=DEFAULT_OWNER,
                  member_count=6, members={11: "member", 12: "member",
                                         13: "member"},
                  clock={"now": NOW}, strict=True)
    params.update(kwargs)
    return FakeTelegramSession(**params)


async def _get(bot: Bot, user_id: int):
    return await bot.get_chat_member(chat_id=DEFAULT_CHAT, user_id=user_id)


def _status(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


def _until(member) -> int:
    value = getattr(member, "until_date", 0)
    if hasattr(value, "timestamp"):
        return int(value.timestamp())
    return int(value or 0)


async def _close(bot: Bot) -> None:
    await bot.session.close()


@pytest.mark.asyncio
async def test_restrict_get_ban_unban_and_until_expiry(tmp_path):
    run = start_run(scenario="virtual-state-members", seed=7,
                    config={"now": NOW, "members": [11, 12]},
                    expected="mutation is visible through GetChatMember")
    session = _session(participants=[
        VirtualParticipant(13, "administrator", first_name="Participant")])
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    verdict = "FAIL"
    try:
        owner = await _get(bot, DEFAULT_OWNER)
        admin = await _get(bot, 13)
        run.check("owner_is_creator", expected="creator",
                  actual=_status(owner))
        run.check("admin_preserved", expected="administrator",
                  actual=_status(admin))

        until = NOW + 60
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until, use_independent_chat_permissions=True)
        restricted = await _get(bot, 11)
        run.check("restricted_status", expected="restricted",
                  actual=_status(restricted))
        run.check("restricted_is_member", expected=True,
                  actual=bool(getattr(restricted, "is_member", False)))
        run.check("restricted_until", expected=until,
                  actual=_until(restricted))
        run.check("restricted_send_denied", expected=False,
                  actual=bool(getattr(restricted, "can_send_messages", True)))

        session.advance_to(until - 1)
        run.check("still_restricted_before_expiry", expected="restricted",
                  actual=_status(await _get(bot, 11)))
        session.advance_to(until)
        restored = await _get(bot, 11)
        run.check("expired_to_member", expected="member",
                  actual=_status(restored))
        run.check("expired_until_cleared", expected=0,
                  actual=_until(restored))

        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=12)
        banned = await _get(bot, 12)
        run.check("banned_status", expected="kicked",
                  actual=_status(banned))
        run.check("banned_not_member", expected=False,
                  actual=bool(getattr(banned, "is_member", False)))
        await bot.unban_chat_member(chat_id=DEFAULT_CHAT, user_id=12,
                                    only_if_banned=True)
        unbanned = await _get(bot, 12)
        run.check("unbanned_status", expected="left",
                  actual=_status(unbanned))
        run.check("unbanned_is_member", expected=False,
                  actual=bool(getattr(unbanned, "is_member", False)))
        session.join_chat(12)
        rejoined = await _get(bot, 12)
        run.check("rejoined_after_unban", expected="member",
                  actual=_status(rejoined))
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001 - the log must record the FAIL
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=session.export_state())
        await _close(bot)
    loaded = load_run(run.run_id)
    assert loaded.summary["verdict"] == "PASS"
    assert any(e["type"] == "restriction_applied" for e in loaded.replay())
    assert any(e["type"] == "restriction_expired" for e in loaded.replay())


@pytest.mark.asyncio
async def test_delete_pin_and_poll_state(tmp_path):
    run = start_run(scenario="virtual-state-messages-polls", seed=11,
                    config={"now": NOW},
                    expected="delete/pin/poll change the virtual chat")
    session = _session()
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    verdict = "FAIL"
    try:
        message = await bot.send_message(chat_id=DEFAULT_CHAT, text="hello")
        run.check("message_created", expected=True,
                  actual=any(m["message_id"] == message.message_id
                             for m in session.messages))
        await bot.delete_message(chat_id=DEFAULT_CHAT,
                                 message_id=message.message_id)
        run.check("message_deleted_from_state", expected=False,
                  actual=any(m["message_id"] == message.message_id
                             for m in session.messages))

        pinned_message = await bot.send_message(chat_id=DEFAULT_CHAT,
                                                text="pin me")
        await bot.pin_chat_message(chat_id=DEFAULT_CHAT,
                                   message_id=pinned_message.message_id)
        run.check("pin_present", expected=True,
                  actual=session.is_pinned(DEFAULT_CHAT,
                                           pinned_message.message_id))
        await bot.unpin_chat_message(chat_id=DEFAULT_CHAT,
                                     message_id=pinned_message.message_id)
        run.check("pin_removed", expected=False,
                  actual=session.is_pinned(DEFAULT_CHAT,
                                           pinned_message.message_id))

        poll_message = await bot.send_poll(
            chat_id=DEFAULT_CHAT, question="Test?", options=["Yes", "No"],
            is_anonymous=False, type="regular", allows_multiple_answers=False,
            open_period=30, disable_notification=True)
        poll_id = session.poll_by_message[poll_message.message_id]
        session.apply_answer(poll_id, 11, (0,))
        session.advance_to(NOW + 29)
        run.check("poll_open_before_deadline", expected=False,
                  actual=session.poll_snapshot(poll_id)["is_closed"])
        session.advance_to(NOW + 30)
        snapshot = session.poll_snapshot(poll_id)
        run.check("poll_closed_by_timer", expected=True,
                  actual=snapshot["is_closed"])
        run.check("poll_total_is_real", expected=1,
                  actual=snapshot["total_voter_count"])
        stopped = await bot.stop_poll(chat_id=DEFAULT_CHAT,
                                      message_id=poll_message.message_id)
        run.check("stop_poll_returns_closed", expected=True,
                  actual=bool(stopped.is_closed))
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=session.export_state())
        await _close(bot)
    loaded = load_run(run.run_id)
    assert loaded.summary["verdict"] == "PASS"
    types = [e["type"] for e in loaded.replay()]
    assert "message_deleted" in types
    assert "message_pinned" in types
    assert "message_unpinned" in types
    assert "poll_created" in types
    assert "ballot" in types
    assert "poll_closed_by_timer" in types
    assert loaded.final_state["polls"][0]["is_closed"] is True


@pytest.mark.asyncio
async def test_configured_participants_identity_and_membership_changes():
    run = start_run(scenario="virtual-state-participants", seed=3,
                    config={"participants": 3},
                    expected="names/usernames/roles/join-leave are real")
    session = _session(participants=[
        VirtualParticipant(201, "member", first_name="Ivan",
                           username=None, nickname="ivan"),
        VirtualParticipant(202, "member", first_name="Ivan",
                           username="same_name"),
        VirtualParticipant(203, "administrator", first_name="Admin",
                           username="admin203"),
        VirtualParticipant(204, "restricted", first_name="Muted",
                           username="muted204"),
        VirtualParticipant(205, "banned", first_name="Banned",
                           username="banned205"),
        VirtualParticipant(206, "left", first_name="Gone",
                           username="gone206"),
    ])
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    verdict = "FAIL"
    try:
        no_username = await _get(bot, 201)
        duplicate_name = await _get(bot, 202)
        admin = await _get(bot, 203)
        run.check("missing_username_stays_missing", expected=None,
                  actual=no_username.user.username)
        run.check("same_name_is_not_identity", expected="Ivan",
                  actual=duplicate_name.user.first_name)
        run.check("same_name_different_id", expected=True,
                  actual=(no_username.user.id != duplicate_name.user.id))
        run.check("admin_role", expected="administrator",
                  actual=_status(admin))
        run.check("configured_restricted_role", expected="restricted",
                  actual=_status(await _get(bot, 204)))
        run.check("configured_banned_role", expected="kicked",
                  actual=_status(await _get(bot, 205)))
        run.check("configured_left_role", expected="left",
                  actual=_status(await _get(bot, 206)))
        run.check("member_count", expected=6,
                  actual=await bot.get_chat_member_count(
                      chat_id=DEFAULT_CHAT))

        session.set_username(201, "changed_name")
        changed = await _get(bot, 201)
        run.check("username_change_visible", expected="changed_name",
                  actual=changed.user.username)

        session.set_member_status(201, "left")
        run.check("leave_visible", expected="left",
                  actual=_status(await _get(bot, 201)))
        session.set_member_status(201, "member")
        run.check("return_visible", expected="member",
                  actual=_status(await _get(bot, 201)))

        first = compose_participants(8, seed=99)
        second = compose_participants(8, seed=99)
        run.check("seeded_composition_repeatable", expected=True,
                  actual=([p.__dict__ for p in first]
                          == [p.__dict__ for p in second]))
        run.check("seeded_composition_count", expected=8,
                  actual=len(first))
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=session.export_state())
        await _close(bot)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_membership_semantics_ban_kick_unban_leave_rejoin_and_roles():
    run = start_run(
        scenario="virtual-state-membership-semantics", seed=8,
        config={"now": NOW, "members": [11, 12]},
        expected=("ban is kicked; unban is left (never auto-rejoin); "
                  "kick is left and can rejoin; restrictions/roles preserved"))
    session = _session(members={11: "member", 12: "member"}, participants=[
        VirtualParticipant(13, "administrator", first_name="Admin")])
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    verdict = "FAIL"
    try:
        owner = await _get(bot, DEFAULT_OWNER)
        admin = await _get(bot, 13)
        run.check("owner_is_creator", expected="creator",
                  actual=_status(owner))
        run.check("admin_is_administrator", expected="administrator",
                  actual=_status(admin))

        # A member restriction stays restricted until expiry and then returns
        # to ordinary member.
        until = NOW + 60
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until, use_independent_chat_permissions=True)
        restricted = await _get(bot, 11)
        run.check("member_restricted", expected="restricted",
                  actual=_status(restricted))
        run.check("member_restricted_is_member", expected=True,
                  actual=bool(getattr(restricted, "is_member", False)))
        session.advance_to(until - 1)
        run.check("still_restricted_before_expiry", expected="restricted",
                  actual=_status(await _get(bot, 11)))
        session.advance_to(until)
        expired = await _get(bot, 11)
        run.check("expiry_returns_member", expected="member",
                  actual=_status(expired))
        run.check("expiry_clears_until", expected=0,
                  actual=_until(expired))

        # Explicit unmute restores an unrestricted member.
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=True),
            until_date=NOW + 120, use_independent_chat_permissions=True)
        run.check("second_restriction_applied", expected="restricted",
                  actual=_status(await _get(bot, 11)))
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=True),
            use_independent_chat_permissions=True)
        run.check("explicit_unmute_member", expected="member",
                  actual=_status(await _get(bot, 11)))

        # An indefinite media-only restriction (send_messages stays True)
        # also remains restricted until explicitly restored.
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=True,
                                        can_send_photos=False),
            use_independent_chat_permissions=True)
        media = await _get(bot, 11)
        run.check("media_indefinite_restricted", expected="restricted",
                  actual=_status(media))
        run.check("media_indefinite_is_member", expected=True,
                  actual=bool(getattr(media, "is_member", False)))
        run.check("media_indefinite_text_allowed", expected=True,
                  actual=bool(getattr(media, "can_send_messages", False)))
        run.check("media_indefinite_photos_denied", expected=False,
                  actual=bool(getattr(media, "can_send_photos", True)))
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=True,
                                        can_send_photos=True),
            use_independent_chat_permissions=True)
        run.check("media_indefinite_restored", expected="member",
                  actual=_status(await _get(bot, 11)))

        # Voluntary leave is left and does not keep a restriction.
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=11,
            permissions=ChatPermissions(can_send_messages=False),
            use_independent_chat_permissions=True)
        session.exit_chat(11)
        left = await _get(bot, 11)
        run.check("voluntary_leave_is_left", expected="left",
                  actual=_status(left))
        run.check("voluntary_leave_not_member", expected=False,
                  actual=bool(getattr(left, "is_member", False)))
        left_event = await session.chat_member_event(11, joined=False,
                                                     at=NOW)
        run.check("leave_event_new_status", expected="left",
                  actual=_status(left_event.new_chat_member))
        session.join_chat(11)
        run.check("rejoin_after_leave", expected="member",
                  actual=_status(await _get(bot, 11)))

        # Ban: kicked/banned and cannot rejoin until unbanned.
        ban_until = NOW + 90
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=12,
                                  until_date=ban_until)
        banned = await _get(bot, 12)
        run.check("ban_status", expected="kicked",
                  actual=_status(banned))
        run.check("ban_not_member", expected=False,
                  actual=bool(getattr(banned, "is_member", False)))
        run.check("ban_until_date", expected=ban_until,
                  actual=_until(banned))
        session.join_chat(12)
        run.check("banned_cannot_rejoin", expected="kicked",
                  actual=_status(await _get(bot, 12)))
        deny_restrict = await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=12,
            permissions=ChatPermissions(can_send_messages=False),
            use_independent_chat_permissions=True)
        run.check("restrict_absent_does_not_resurrect", expected="kicked",
                  actual=_status(await _get(bot, 12)))
        run.check("restrict_absent_returns_ok", expected=True,
                  actual=bool(deny_restrict))

        # Explicit unban removes the ban but returns absence, not membership;
        # the user can then rejoin via a join event/link.
        await bot.unban_chat_member(chat_id=DEFAULT_CHAT, user_id=12,
                                    only_if_banned=True)
        unbanned = await _get(bot, 12)
        run.check("unban_status_left", expected="left",
                  actual=_status(unbanned))
        run.check("unban_not_member", expected=False,
                  actual=bool(getattr(unbanned, "is_member", False)))
        run.check("unban_clears_until", expected=0,
                  actual=_until(unbanned))
        restrict_left = await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=12,
            permissions=ChatPermissions(can_send_messages=False),
            use_independent_chat_permissions=True)
        run.check("restrict_left_stays_absent", expected="left",
                  actual=_status(await _get(bot, 12)))
        run.check("restrict_left_returns_ok", expected=True,
                  actual=bool(restrict_left))
        join_event = await session.chat_member_event(12, joined=True, at=NOW)
        run.check("join_event_old_left", expected="left",
                  actual=_status(join_event.old_chat_member))
        run.check("join_event_new_member", expected="member",
                  actual=_status(join_event.new_chat_member))
        run.check("rejoin_after_unban", expected="member",
                  actual=_status(await _get(bot, 12)))

        # Kick is ban + immediate unban: absence without a lingering ban, so
        # the participant can rejoin right away.
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=11)
        await bot.unban_chat_member(chat_id=DEFAULT_CHAT, user_id=11,
                                    only_if_banned=True)
        kicked = await _get(bot, 11)
        run.check("kick_is_left", expected="left",
                  actual=_status(kicked))
        run.check("kick_not_member", expected=False,
                  actual=bool(getattr(kicked, "is_member", False)))
        session.join_chat(11)
        run.check("kick_can_rejoin", expected="member",
                  actual=_status(await _get(bot, 11)))

        # Temporary ban expiry also yields absence, not rebirth as a member.
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=11,
                                  until_date=NOW + 100)
        run.check("temporary_ban_status", expected="kicked",
                  actual=_status(await _get(bot, 11)))
        session.advance_to(NOW + 100)
        ban_expired = await _get(bot, 11)
        run.check("temporary_ban_expiry_left", expected="left",
                  actual=_status(ban_expired))
        run.check("temporary_ban_expiry_not_member", expected=False,
                  actual=bool(getattr(ban_expired, "is_member", False)))
        session.join_chat(11)
        run.check("rejoin_after_temp_ban", expected="member",
                  actual=_status(await _get(bot, 11)))

        # Admin/owner roles are never silently rewritten by restrictions or
        # bans; the explicit demotion path is separate.
        await bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=13,
            permissions=ChatPermissions(can_send_messages=False),
            use_independent_chat_permissions=True)
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT, user_id=13)
        await bot.unban_chat_member(chat_id=DEFAULT_CHAT, user_id=13,
                                    only_if_banned=True)
        run.check("admin_preserved", expected="administrator",
                  actual=_status(await _get(bot, 13)))
        await bot.ban_chat_member(chat_id=DEFAULT_CHAT,
                                  user_id=DEFAULT_OWNER)
        run.check("owner_preserved", expected="creator",
                  actual=_status(await _get(bot, DEFAULT_OWNER)))
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=session.export_state())
        await _close(bot)
    loaded = load_run(run.run_id)
    assert loaded.summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_strict_mode_rejects_unmapped_telegram_methods():
    run = start_run(scenario="virtual-state-strict", seed=5,
                    config={"strict": True},
                    expected="an unmapped Telegram call is visible")
    session = _session(strict=True)
    bot = Bot(BOT_TOKEN, session=session)
    run.attach_session(session)
    verdict = "FAIL"
    try:
        with pytest.raises(UnsupportedTelegramMethod):
            await bot.set_chat_title(chat_id=DEFAULT_CHAT, title="Denied")
        run.check("strict_raises", expected=True, actual=True)

        lenient = _session(strict=False)
        lenient_bot = Bot(BOT_TOKEN, session=lenient)
        try:
            result = await lenient_bot.set_chat_title(
                chat_id=DEFAULT_CHAT, title="Allowed")
            run.check("lenient_acknowledges", expected=True,
                      actual=bool(result))
        finally:
            await _close(lenient_bot)
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=session.export_state())
        await _close(bot)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


def test_run_log_is_durable_and_replayable(tmp_path):
    run = start_run(scenario="virtual-state-log", seed=1,
                    config={"purpose": "loader"}, expected="durable files",
                    root=tmp_path / "evidence")
    session = _session()
    run.attach_session(session)
    run.check("example", expected=1, actual=1)
    summary = run.finish("PASS", virtual_state=session.export_state())
    assert summary["verdict"] == "PASS"
    loaded = load_run(run.run_id, root=tmp_path / "evidence")
    assert loaded.metadata["seed"] == 1
    assert loaded.events[-1]["type"] == "verdict"
    assert loaded.final_state["chat_id"] == DEFAULT_CHAT
    assert list(loaded.replay())[-1]["type"] == "verdict"
    assert (run.directory / "events.jsonl").exists()
    assert (run.directory / "timeline.md").exists()
