"""Deterministic end-to-end scenarios on the virtual Telegram environment.

The production Dispatcher/handlers, vote lifecycle, moderation executor, shop
stores and SQLite file are real.  Only the Telegram boundary is virtual, and
its state is read back independently through ``get_chat_member``/poll snapshots.
Every case writes a durable run log under
``WorkspaceData/evidence/virtual-telegram-sim``.
"""
from __future__ import annotations

import pytest

from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_orders import OrderStatus
from tests.support.virtual_telegram_log import load_run, start_run
from tests.support.virtual_telegram_sim import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    VirtualParticipant,
    build_stack,
    compose_participants,
    latest_vote,
    moderation_target,
    publish_via_worker,
    purchase,
    restart,
)

POLL_SECONDS = 600


def _set_policy(monkeypatch):
    # 2.58.344 policy switched to the single-decision rule; only the
    # poll duration remains a scenario input.
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)


def _policy(*, capability: str, target_user_id: int,
            seconds: int = POLL_SECONDS,
            duration_seconds: int = 600) -> dict:
    return conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=duration_seconds,
        cadence=1,
        target_scope="member",
        target_user_id=int(target_user_id),
        target_username=f"u{int(target_user_id)}",
        target_label=f"U{int(target_user_id)}",
        initiator_user_id=DEFAULT_BUYER,
        revision=1,
        decision_mode="poll",
        poll_duration_seconds=POLL_SECONDS)


def _people(size: int) -> list[VirtualParticipant]:
    """Owner + target + a deterministic population of exactly ``size``."""
    people = [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Owner",
                           username="owner"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Target",
                           username="u5005"),
    ]
    if size > 3:
        people.append(VirtualParticipant(30000, "administrator",
                                         first_name="Admin",
                                         username="admin30000"))
    filler_count = size - len(people)
    if filler_count > 0:
        people.extend(compose_participants(
            filler_count, seed=1000 + size, start_user_id=40000,
            owner_id=None))
    return people


def _voters(size: int) -> list[int]:
    return [participant.user_id for participant in _people(size)]


def _fixed_people() -> list[VirtualParticipant]:
    """A populated chat with stable voter/target ids for moderation cases."""
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Owner",
                           username="owner"),
        VirtualParticipant(11, "member", first_name="First",
                           username="u11"),
        VirtualParticipant(12, "member", first_name="Second",
                           username="u12"),
        VirtualParticipant(13, "member", first_name="Third",
                           username="u13"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Target",
                           username="u5005"),
        VirtualParticipant(5006, "member", first_name="Target2",
                           username="u5006"),
        VirtualParticipant(30000, "administrator", first_name="Admin",
                           username="admin30000"),
    ]


async def _member(stack, user_id: int):
    return await stack.bot.get_chat_member(chat_id=DEFAULT_CHAT,
                                           user_id=int(user_id))


def _status(member) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


def _until(member) -> int:
    value = getattr(member, "until_date", 0)
    if hasattr(value, "timestamp"):
        return int(value.timestamp())
    return int(value or 0)


def _texts(stack) -> list[str]:
    return [str(message.get("text") or "") for message in stack.session.messages]


def _mentions_approved(stack) -> bool:
    return any("\u0413\u043e\u043b\u043e\u0441\u043e\u0432\u0430\u043d\u0438\u0435 "
               "\u043f\u0440\u043e\u0448\u043b\u043e"
               in text for text in _texts(stack))


def _mentions_rejected(stack) -> bool:
    return any("\u0413\u043e\u043b\u043e\u0441\u043e\u0432\u0430\u043d\u0438\u0435 "
               "\u043d\u0435 \u043f\u0440\u043e\u0448\u043b\u043e" in text
               or "\u043d\u0438\u043a\u0442\u043e \u043d\u0435 "
               "\u0443\u0447\u0430\u0441\u0442\u0432\u043e\u0432\u0430\u043b"
               in text
               or "\u043d\u0438\u0447\u044c\u0435\u0439" in text
               for text in _texts(stack))


async def _open_moderation(stack, *, capability: str = "mute",
                           target: int = DEFAULT_TARGET,
                           buyer: int = DEFAULT_BUYER,
                           duration_seconds: int = 600):
    order = await purchase(
        stack, ProductKey.MODERATION, price=0, buyer=buyer,
        duration_seconds=duration_seconds,
        target=moderation_target(target_user_id=target,
                                 duration_seconds=duration_seconds,
                                 capability=capability),
        vote_policy=_policy(capability=capability, target_user_id=target,
                            duration_seconds=duration_seconds))
    await publish_via_worker(stack)
    return order, latest_vote(stack, order.order_id)


def _finish(run, verdict: str, stack) -> None:
    run.finish(verdict,
               virtual_state=stack.session.export_state() if stack else None)


def _log_vote(run, stack, vote_id: str, order_id: str) -> None:
    """Record the product-side result next to the independent virtual state."""
    row = stack.vote_store.get(vote_id)
    run.event("vote_result", source="product_db", vote_id=str(vote_id),
              order_id=str(order_id), state=row.state,
              failure_reason=row.failure_reason,
              result=dict(row.result or {}))
    order = stack.shop_store.get(order_id)
    run.event("order_state", source="product_db", order_id=str(order_id),
              status=str(getattr(order.status, "value", order.status)))


async def _maybe_close(stack) -> None:
    if stack is not None:
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [3, 4, 10, 50, 100])
async def test_single_decision_rule_is_chat_size_independent(
        tmp_path, monkeypatch, size):
    _set_policy(monkeypatch)
    cases = (
        (1, 0, True),
        (0, 1, False),
        (0, 0, False),
        (1, 1, False),
        (2, 1, True),
    )
    for yes, no, approved in cases:
        run = start_run(
            scenario=f"single-rule-size-{size}-{yes}for-{no}against",
            seed=size,
            config={"chat_size": size, "yes": yes, "no": no,
                    "poll_seconds": POLL_SECONDS,
                    "participants": [p.__dict__ for p in _people(size)],
                    "policy": _policy(capability="mute",
                                      target_user_id=DEFAULT_TARGET)},
            expected="approved" if approved else "rejected")
        stack = None
        verdict = "FAIL"
        try:
            case_dir = tmp_path / f"size-{size}-{yes}-{no}"
            case_dir.mkdir(parents=True, exist_ok=True)
            stack = await build_stack(
                case_dir, price=0,
                member_count=size + 1, participants=_people(size),
                seed=size, strict=True)
            run.attach_session(stack.session)
            stack.run_log = run
            order, vote = await _open_moderation(stack)
            voters = _voters(size)
            index = 0
            for _ in range(yes):
                await stack.cast(vote.vote_id, voters[index], votes.OPTION_YES)
                index += 1
            for _ in range(no):
                await stack.cast(vote.vote_id, voters[index], votes.OPTION_NO)
                index += 1
            stack.advance(POLL_SECONDS + 1)
            await stack.run_vote_worker()
            _log_vote(run, stack, vote.vote_id, order.order_id)

            row = stack.vote_store.get(vote.vote_id)
            target = await _member(stack, DEFAULT_TARGET)
            order_row = stack.shop_store.get(order.order_id)
            run.check("chat_size", expected=size,
                      actual=len(_people(size)))
            run.check("tally_yes", expected=yes, actual=int(row.result["yes"]))
            run.check("tally_no", expected=no, actual=int(row.result["no"]))
            run.check("approved", expected=approved,
                      actual=bool(row.result["approved"]))
            run.check("virtual_target_status",
                      expected="restricted" if approved else "member",
                      actual=_status(target))
            run.check("order_status",
                      expected=OrderStatus.DELIVERED if approved
                      else OrderStatus.CANCELLED,
                      actual=order_row.status)
            run.check("bot_result_consistent", expected=True,
                      actual=(_mentions_approved(stack) if approved
                              else _mentions_rejected(stack)))
            verdict = ("PASS" if all(check["ok"] for check in run.checks)
                       else "FAIL")
        except Exception as exc:      # noqa: BLE001 - durable FAIL evidence
            run.error(f"{exc.__class__.__name__}: {exc}")
            raise
        finally:
            _finish(run, verdict, stack)
            await _maybe_close(stack)
        assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_moderation_apply_unmute_and_expiry_are_visible(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(
        scenario="moderation-apply-unmute-expiry", seed=21,
        config={"poll_seconds": POLL_SECONDS,
                "participants": [p.__dict__ for p in _fixed_people()]},
        expected="restricted -> member by unmute and by clock expiry")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=21,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run

        order, vote = await _open_moderation(stack, capability="mute",
                                             duration_seconds=3600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)

        applied = await _member(stack, DEFAULT_TARGET)
        state = stack.session.member_state(DEFAULT_TARGET)
        until = _until(applied)
        run.check("applied_status", expected="restricted",
                  actual=_status(applied))
        run.check("applied_is_member", expected=True,
                  actual=bool(getattr(applied, "is_member", False)))
        run.check("applied_until_matches_state", expected=state.until_date,
                  actual=until)
        run.check("applied_until_is_clock_plus_term",
                  expected=int(stack.clock["now"]) + 3600, actual=until)
        run.check("applied_send_denied", expected=False,
                  actual=bool(getattr(applied, "can_send_messages", True)))
        run.check("vote_executed", expected=votes.VOTE_EXECUTED,
                  actual=stack.vote_store.get(vote.vote_id).state)
        run.check("order_delivered", expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(order.order_id).status)
        run.check("bot_result_approved", expected=True,
                  actual=_mentions_approved(stack))

        # The controlled clock expires the applied restriction.
        stack.advance(max(0, until - int(stack.clock["now"])))
        expired = await _member(stack, DEFAULT_TARGET)
        run.check("clock_expiry_restored", expected="member",
                  actual=_status(expired))
        run.check("clock_expiry_until_cleared", expected=0,
                  actual=_until(expired))
        run.check("clock_expiry_vote_stays_executed",
                  expected=votes.VOTE_EXECUTED,
                  actual=stack.vote_store.get(vote.vote_id).state)
        run.check("clock_expiry_order_delivered",
                  expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(order.order_id).status)

        # 2.58.344: a purchased reverse may lift only a restriction this shop
        # applied and journaled.  A manually restricted target has no shop
        # origin, so the vote is refused and the virtual state is unchanged.
        other = 5006
        stack.session.set_member_status(
            other, "restricted", until_date=int(stack.clock["now"]) + 3600,
            permissions={"can_send_messages": False})
        unmute_order, unmute_vote = await _open_moderation(
            stack, capability="unmute", target=other, duration_seconds=3600)
        await stack.cast(unmute_vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, unmute_vote.vote_id, unmute_order.order_id)
        after_unmute = await _member(stack, other)
        row = stack.vote_store.get(unmute_vote.vote_id)
        run.check("manual_unmute_refused", expected=votes.VOTE_FAILED,
                  actual=row.state)
        run.check("manual_unmute_reason", expected="protected_restriction",
                  actual=row.failure_reason)
        run.check("manual_unmute_keeps_restriction", expected="restricted",
                  actual=_status(after_unmute))
        run.check("manual_unmute_order_cancelled",
                  expected=OrderStatus.CANCELLED,
                  actual=stack.shop_store.get(unmute_order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_kick_product_effect_is_absence_and_allows_rejoin(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="moderation-kick-absence", seed=28,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="kick -> left absence; join returns member")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=28,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack, capability="kick",
                                             duration_seconds=600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        kicked = await _member(stack, DEFAULT_TARGET)
        row = stack.vote_store.get(vote.vote_id)
        run.check("kick_status_left", expected="left",
                  actual=_status(kicked))
        run.check("kick_not_member", expected=False,
                  actual=bool(getattr(kicked, "is_member", False)))
        run.check("kick_vote_executed", expected=votes.VOTE_EXECUTED,
                  actual=row.state)
        run.check("kick_order_delivered", expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(order.order_id).status)
        run.check("kick_is_ban_then_unban", expected=(1, 1),
                  actual=(len(stack.session.banned),
                          len(stack.session.unbanned)))

        # Absence without a lingering ban means the user can return later.
        event = await stack.membership_transition(DEFAULT_TARGET,
                                                  joined=True)
        run.check("join_event_new_member", expected="member",
                  actual=_status(event.new_chat_member))
        run.check("rejoined_after_kick", expected="member",
                  actual=_status(await _member(stack, DEFAULT_TARGET)))
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_ban_and_unban_virtual_state(tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="moderation-ban-unban", seed=22,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="ban -> kicked, unban -> left (no auto-rejoin)")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=22,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack, capability="ban",
                                             duration_seconds=3600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        banned = await _member(stack, DEFAULT_TARGET)
        run.check("ban_status", expected="kicked", actual=_status(banned))
        run.check("ban_not_member", expected=False,
                  actual=bool(getattr(banned, "is_member", False)))
        run.check("ban_vote_executed", expected=votes.VOTE_EXECUTED,
                  actual=stack.vote_store.get(vote.vote_id).state)

        # A legitimate purchased unban lifts the ban but does not return the
        # target to the chat: real Telegram leaves them absent.
        unban_target_order, unban_target_vote = await _open_moderation(
            stack, capability="unban", target=DEFAULT_TARGET,
            duration_seconds=3600)
        await stack.cast(unban_target_vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, unban_target_vote.vote_id,
                  unban_target_order.order_id)
        unbanned_target = await _member(stack, DEFAULT_TARGET)
        unban_target_row = stack.vote_store.get(unban_target_vote.vote_id)
        run.check("unban_vote_executed",
                  expected=votes.VOTE_EXECUTED,
                  actual=unban_target_row.state)
        run.check("unban_status_left", expected="left",
                  actual=_status(unbanned_target))
        run.check("unban_not_member", expected=False,
                  actual=bool(getattr(unbanned_target, "is_member", False)))
        run.check("unban_order_delivered",
                  expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(
                      unban_target_order.order_id).status)

        # A purchased unban also needs a shop-origin ban; a manually banned
        # target stays protected and visibly banned.
        other = 5006
        stack.session.set_member_status(other, "banned")
        unban_order, unban_vote = await _open_moderation(
            stack, capability="unban", target=other, duration_seconds=3600)
        await stack.cast(unban_vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, unban_vote.vote_id, unban_order.order_id)
        restored = await _member(stack, other)
        row = stack.vote_store.get(unban_vote.vote_id)
        run.check("manual_unban_refused", expected=votes.VOTE_FAILED,
                  actual=row.state)
        run.check("manual_unban_reason", expected="protected_restriction",
                  actual=row.failure_reason)
        run.check("manual_unban_keeps_ban", expected="kicked",
                  actual=_status(restored))
        run.check("manual_unban_order_cancelled",
                  expected=OrderStatus.CANCELLED,
                  actual=stack.shop_store.get(unban_order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_vote_change_and_retract_before_close(tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="vote-change-retract", seed=23,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="last update wins before close")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=23,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        changed_order, changed_vote = await _open_moderation(
            stack, target=5005)
        await stack.cast(changed_vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(changed_vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(changed_vote.vote_id, 13, votes.OPTION_YES)
        await stack.cast(changed_vote.vote_id, 13, votes.OPTION_NO)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, changed_vote.vote_id, changed_order.order_id)
        changed = stack.vote_store.get(changed_vote.vote_id)
        run.check("changed_yes", expected=2, actual=int(changed.result["yes"]))
        run.check("changed_no", expected=1, actual=int(changed.result["no"]))
        run.check("changed_approved", expected=True,
                  actual=bool(changed.result["approved"]))
        run.check("changed_order_delivered", expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(changed_order.order_id).status)

        retract_order, retract_vote = await _open_moderation(
            stack, target=5006)
        await stack.cast(retract_vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(retract_vote.vote_id, 12, votes.OPTION_NO)
        await stack.cast(retract_vote.vote_id, 13, votes.OPTION_YES)
        await stack.cast(retract_vote.vote_id, 13, None)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, retract_vote.vote_id, retract_order.order_id)
        retracted = stack.vote_store.get(retract_vote.vote_id)
        run.check("retracted_yes", expected=1,
                  actual=int(retracted.result["yes"]))
        run.check("retracted_no", expected=1,
                  actual=int(retracted.result["no"]))
        run.check("retracted_rejected_reason", expected="tie",
                  actual=retracted.result.get("reason"))
        run.check("retracted_order_cancelled",
                  expected=OrderStatus.CANCELLED,
                  actual=stack.shop_store.get(retract_order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_late_vote_after_timer_close_is_ignored(tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="late-vote-after-close", seed=24,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="post-close artifact does not change the tally")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=24,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_NO)
        stack.advance(POLL_SECONDS + 1)
        snapshot = stack.session.poll_snapshot(vote.poll_id)
        run.check("poll_closed_before_late_update", expected=True,
                  actual=snapshot["is_closed"])
        # A delivered transport artifact after the virtual poll closed: the
        # virtual total is NOT changed, the lifecycle must exclude it.
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES, stale=True)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        row = stack.vote_store.get(vote.vote_id)

        run.check("late_yes_not_counted", expected=0,
                  actual=int(row.result["yes"]))
        run.check("real_no_counted", expected=1,
                  actual=int(row.result["no"]))
        run.check("late_excluded_reported", expected=1,
                  actual=int(row.result.get("late_excluded", 0)))
        run.check("not_approved", expected=False,
                  actual=bool(row.result["approved"]))
        run.check("target_untouched", expected="member",
                  actual=_status(await _member(stack, DEFAULT_TARGET)))
        run.check("order_cancelled", expected=OrderStatus.CANCELLED,
                  actual=stack.shop_store.get(order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_poll_closed_by_own_timer_still_decides(tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="poll-timer-close", seed=25,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="timer close tallies the recorded ballots")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=25,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        snapshot = stack.session.poll_snapshot(vote.poll_id)
        run.check("virtual_poll_self_closed", expected=True,
                  actual=snapshot["is_closed"])
        run.check("virtual_closed_at_matches_timer",
                  expected=snapshot["closes_at"],
                  actual=snapshot["closed_at"])
        # Telegram rejects stopPoll on an already self-closed poll.
        stack.session.stop_poll_raises = True
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        row = stack.vote_store.get(vote.vote_id)
        run.check("executed_from_durable_ballots",
                  expected=votes.VOTE_EXECUTED, actual=row.state)
        run.check("tally_yes", expected=3, actual=int(row.result["yes"]))
        run.check("stopped_is_false", expected=False,
                  actual=bool(row.result.get("stopped")))
        run.check("closed_source", expected="self_closed",
                  actual=str(row.result.get("closed_source")))
        run.check("effect_applied", expected="restricted",
                  actual=_status(await _member(stack, DEFAULT_TARGET)))
        run.check("order_delivered", expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_restart_mid_vote_preserves_virtual_ballots(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="restart-mid-vote", seed=27,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="open poll and received ballot survive restart")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=27,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        poll_id = vote.poll_id
        run.check("ballot_before_restart", expected=[0],
                  actual=list(stack.session.poll_snapshot(poll_id)["ballots"]
                              .get(11, ())))

        stack = await restart(stack)
        snapshot = stack.session.poll_snapshot(poll_id)
        run.check("poll_still_open_after_restart", expected=False,
                  actual=snapshot["is_closed"])
        run.check("ballot_persists_after_restart", expected=[0],
                  actual=list(snapshot["ballots"].get(11, ())))
        run.check("scheduler_clock_aligned", expected=int(stack.now.timestamp()),
                  actual=int(stack.clock["now"]))

        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        row = stack.vote_store.get(vote.vote_id)
        run.check("mid_vote_restart_executed", expected=votes.VOTE_EXECUTED,
                  actual=row.state)
        run.check("tally_after_restart", expected=(2, 0),
                  actual=(int(row.result["yes"]), int(row.result["no"])))
        run.check("effect_after_restart", expected="restricted",
                  actual=_status(await _member(stack, DEFAULT_TARGET)))
        run.check("single_effect_after_restart", expected=1,
                  actual=len(stack.session.restricted))
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"


@pytest.mark.asyncio
async def test_restart_preserves_virtual_state_without_duplicate_effect(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    run = start_run(scenario="restart-persists-applied-effect", seed=26,
                    config={"poll_seconds": POLL_SECONDS},
                    expected="applied restriction survives restart exactly once")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(tmp_path, price=0, member_count=8,
                                  participants=_fixed_people(), seed=26,
                                  strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        _log_vote(run, stack, vote.vote_id, order.order_id)
        before = await _member(stack, DEFAULT_TARGET)
        until = _until(before)
        effects_before = len(stack.session.restricted)
        run.check("applied_before_restart", expected="restricted",
                  actual=_status(before))
        run.check("effect_logged_once_before", expected=1,
                  actual=effects_before)

        stack = await restart(stack)
        after = await _member(stack, DEFAULT_TARGET)
        run.check("state_persists_after_restart", expected="restricted",
                  actual=_status(after))
        run.check("until_persists_after_restart", expected=until,
                  actual=_until(after))
        run.check("poll_state_persists_after_restart", expected=True,
                  actual=stack.session.poll_snapshot(vote.poll_id)["is_closed"])
        await stack.run_vote_worker()
        run.check("no_duplicate_effect_after_restart", expected=effects_before,
                  actual=len(stack.session.restricted))
        run.check("vote_stays_executed_after_restart",
                  expected=votes.VOTE_EXECUTED,
                  actual=stack.vote_store.get(vote.vote_id).state)
        run.check("order_stays_delivered_after_restart",
                  expected=OrderStatus.DELIVERED,
                  actual=stack.shop_store.get(order.order_id).status)
        verdict = "PASS" if all(check["ok"] for check in run.checks) else "FAIL"
    except Exception as exc:      # noqa: BLE001
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        _finish(run, verdict, stack)
        await _maybe_close(stack)
    assert load_run(run.run_id).summary["verdict"] == "PASS"
