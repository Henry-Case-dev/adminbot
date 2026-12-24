"""Populated virtual chat: parallel decisions, Stars finance and the viewer.

This is one scenario on the restored virtual stand, not a second simulator.
The real product stack (Dispatcher, vote lifecycle, moderation effect, shop
service/ledger, SQLite stores) runs unchanged; only Telegram is virtual and
the run log records what actually happened.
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
    latest_vote,
    moderation_target,
    publish_via_worker,
    purchase,
)
from tools.virtual_sim_viewer.model import load_view
from tools.virtual_sim_viewer.render import render_run

POLL_SECONDS = 600
SECOND_TARGET = 5006
SECOND_BUYER = 7002


def _set_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)


def _policy(*, target_user_id: int) -> dict:
    return conditions.build_deterministic_document(
        capability="mute",
        duration_seconds=600,
        cadence=1,
        target_scope="member",
        target_user_id=int(target_user_id),
        target_username=f"u{int(target_user_id)}",
        target_label=f"U{int(target_user_id)}",
        initiator_user_id=DEFAULT_BUYER,
        revision=1,
        decision_mode="poll",
        poll_duration_seconds=POLL_SECONDS)


def _people() -> list[VirtualParticipant]:
    """Nine participants with distinct ids, roles, aliases and usernames."""
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(SECOND_BUYER, "member", first_name="Второй",
                           username=None),
        VirtualParticipant(11, "member", first_name="Первый",
                           username="u11"),
        VirtualParticipant(12, "member", first_name="Второй",
                           username="u12"),
        VirtualParticipant(13, "administrator", first_name="Админ",
                           username="admin13"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Цель",
                           username="u5005"),
        VirtualParticipant(SECOND_TARGET, "member", first_name="Цель-2",
                           username="u5006"),
        VirtualParticipant(30000, "bot", first_name="Бот", username="adminbot"),
    ]


async def _open(stack, *, target: int, buyer: int, price: int):
    order = await purchase(
        stack, ProductKey.MODERATION, price=price, buyer=buyer,
        duration_seconds=600,
        target=moderation_target(target_user_id=target,
                                 duration_seconds=600,
                                 capability="mute"),
        vote_policy=_policy(target_user_id=target))
    await publish_via_worker(stack)
    return order, latest_vote(stack, order.order_id)


@pytest.mark.asyncio
async def test_populated_chat_parallel_votes_stars_and_viewer(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    root = tmp_path / "evidence"
    run = start_run(
        scenario="populated-parallel-votes-stars", seed=77,
        config={"chat_size": len(_people()), "poll_seconds": POLL_SECONDS,
                "mode": "deterministic",
                "participants": [p.__dict__ for p in _people()]},
        expected="two parallel votes, real finance, visible transcript",
        root=root)
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(
            tmp_path, price=50, member_count=len(_people()),
            participants=_people(), seed=77, strict=True)
        run.attach_session(stack.session)
        stack.run_log = run

        # Two conversations at once: two Stars-paid decisions by different
        # buyers on different targets, both through the real checkout and the
        # real shop executor.
        first_order, first_vote = await _open(
            stack, target=DEFAULT_TARGET, buyer=DEFAULT_BUYER, price=50)
        second_order, second_vote = await _open(
            stack, target=SECOND_TARGET, buyer=SECOND_BUYER, price=50)

        # Participant conversation (virtual ingress, recorded as it arrived).
        run.event("user_message", source="virtual_participant",
                  user_id=11, name="Первый", text="Предлагаю замутить Цель")
        run.event("user_message", source="virtual_participant",
                  user_id=12, name="Второй", text="И Цель-2 тоже")
        run.event("user_message", source="virtual_participant",
                  user_id=13, name="Админ", text="Голосуем")

        # Interleaved ballots arrive as real PollAnswer updates through the
        # real Dispatcher; they belong to different polls.
        await stack.cast(first_vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(second_vote.vote_id, 13, votes.OPTION_YES)
        await stack.cast(first_vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(second_vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()

        for order, vote, target in (
                (first_order, first_vote, DEFAULT_TARGET),
                (second_order, second_vote, SECOND_TARGET)):
            row = stack.vote_store.get(vote.vote_id)
            member = await stack.bot.get_chat_member(
                chat_id=DEFAULT_CHAT, user_id=target)
            status = getattr(member, "status", "")
            status = str(getattr(status, "value", status) or "")
            run.check(f"vote_{target}_executed",
                      expected=votes.VOTE_EXECUTED, actual=row.state)
            run.check(f"vote_{target}_yes", expected=2,
                      actual=int(row.result["yes"]))
            run.check(f"target_{target}_restricted", expected="restricted",
                      actual=status)
            run.check(f"order_{target}_delivered",
                      expected=OrderStatus.DELIVERED,
                      actual=stack.shop_store.get(order.order_id).status)

        # Each paid order produced exactly one real ledger credit.
        run.check("stars_balance", expected=100,
                  actual=stack.shop_store.balance_xtr())
        run.check("first_order_credited", expected=50,
                  actual=sum(entry.amount_xtr for entry in
                             stack.shop_store.entries_for_order(
                                 first_order.order_id)))
        run.check("second_order_credited", expected=50,
                  actual=sum(entry.amount_xtr for entry in
                             stack.shop_store.entries_for_order(
                                 second_order.order_id)))

        verdict = ("PASS" if all(check["ok"] for check in run.checks)
                   else "FAIL")
    except Exception as exc:      # noqa: BLE001 - durable FAIL evidence
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=(
            stack.session.export_state() if stack else None))
        if stack is not None:
            await stack.close()

    loaded = load_run(run.run_id, root=root)
    assert loaded.summary["verdict"] == "PASS"
    types = {event["type"] for event in loaded.replay()}
    assert {"poll_created", "ballot", "restriction_applied",
            "shop_order_created", "user_message"} <= types
    assert len(loaded.final_state["users"]) >= 7

    model = load_view(run.run_id, root=root)
    page = render_run(model, "http://127.0.0.1:8760")
    assert "СИМУЛЯЦИЯ" in page
    assert "Предлагаю замутить Цель" in page
    assert "И Цель-2 тоже" in page
    assert "Голос: Владелец" in page or "Голос: Первый" in page
    assert "Ограничение: Цель" in page and "Ограничение: Цель-2" in page
    assert "Магазин: Модерация" in page
    assert "виртуальное" in page and "реальное" in page
