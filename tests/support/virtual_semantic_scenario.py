"""Scenario helpers for the virtual semantic stand.

One populated virtual Telegram chat (``virtual_telegram_sim``) plus the real
product semantic intake (``ShopModerationIntake`` -> LLM -> typed intent ->
pricing -> checkout -> native vote lifecycle -> moderation effect -> SQLite
ledger/orders).  Nothing here decides a phrase's meaning: a caller supplies
either an LLM (live evidence) or a frozen transport payload (isolated test).

These helpers are test support, not product code.  They are shared by
``tests/test_virtual_semantic_stand.py`` (deterministic mechanics, no keys) and
``scripts/run_virtual_semantic_stand.py`` (real configured LLM).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from services import shop_votes as votes
from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    ShopModerationIntake,
)

from .virtual_semantic import seed_identity_directory
from .virtual_telegram_sim import latest_vote

#: Scenarios described by a natural phrase.  ``expected_*`` are the independent
#: oracle values (scenario configuration), never copied from the product answer.
@dataclass(frozen=True)
class SemanticCase:
    case_id: str
    text: str
    actor: int
    capability: str
    target_user_id: int
    final_status: str
    duration_seconds: int | None = None
    permissions: Mapping[str, bool] = field(default_factory=dict)
    price: int = 0
    yes_voters: tuple[int, ...] = ()


@dataclass
class CaseResult:
    case_id: str
    text: str
    ok: bool
    record: dict[str, Any] = field(default_factory=dict)


def build_intake(stack, llm) -> ShopModerationIntake:
    """The real intake service wired to this stand (same as production)."""
    return ShopModerationIntake(
        store=stack.vote_store,
        service=stack.service,
        llm=llm,
        db=stack.db,
        now_fn=lambda: int(stack.clock["now"]),
    )


def _user_state(stack, user_id: int) -> dict[str, Any]:
    for entry in stack.session.export_state()["users"]:
        if int(entry["user_id"]) == int(user_id):
            return entry
    return {}


async def _publish_vote(stack, order_id: str):
    """Run the real shop executor until the order publishes its vote."""
    results = []
    for _ in range(3):
        batch = await stack.run_shop_worker()
        results.extend(batch or ())
        rows = stack.vote_store.list_for_order(order_id)
        if rows:
            return rows[-1]
    raise AssertionError(f"shop executor published no vote for {order_id}: "
                         f"{[(r.status, getattr(r, 'reason', '')) for r in results]}")


async def _close_and_finalize_vote(stack, vote) -> None:
    snapshot = stack.session.poll_snapshot(vote.poll_id)
    closes_at = int(snapshot.get("closes_at") or 0)
    current = int(stack.clock["now"])
    delta = (closes_at - current + 1) if closes_at > current else 601
    stack.advance(max(1, delta))
    await stack.run_vote_worker()


async def run_semantic_case(stack, intake, run, case: SemanticCase, *,
                            actor_name: str = "",
                            chat_id: int | None = None,
                            established: Mapping | None = None) -> CaseResult:
    """Drive one natural phrase through the real product path on the stand.

    ``established`` is the structured plan handoff the panel passes to the
    real intake (for example the L1 plan's ``match_media``); it is merged by
    the same ``describe(established=...)`` seam as production, never by this
    helper.

    The run log records actual virtual events (participant message, product
    preview, poll, ballots, effect) and independent checks.  Any deviation is
    reported honestly as ``ok=False`` with the typed product status/reason.
    """
    chat_id = int(chat_id if chat_id is not None else stack.session.chat_id)
    actor = int(case.actor)
    record: dict[str, Any] = {
        "case_id": case.case_id,
        "text": case.text,
        "actor": actor,
        "expected": {
            "capability": case.capability,
            "duration_seconds": case.duration_seconds,
            "target_user_id": case.target_user_id,
            "final_status": case.final_status,
            "price_xtr": int(case.price),
        },
    }
    run.event("user_message", source="virtual_participant", user_id=actor,
              name=actor_name or f"U{actor}", text=case.text)

    outcome = await intake.describe(
        user_id=actor, chat_id=chat_id, product_key="moderation",
        text=case.text, established=established)
    record["describe"] = {
        "status": outcome.status,
        "reason": outcome.reason,
        "question": outcome.question,
        "missing": list(outcome.missing),
        "text": outcome.text,
    }
    run.event("intake_describe", source="product_semantic",
              case=case.case_id, status=outcome.status,
              reason=outcome.reason, missing=list(outcome.missing),
              question=outcome.question)
    if outcome.status != STATUS_PREVIEW:
        run.check(f"{case.case_id}:preview", expected=STATUS_PREVIEW,
                  actual=outcome.status)
        record["fail"] = f"describe returned {outcome.status}: {outcome.reason}"
        return CaseResult(case.case_id, case.text, False, record)

    preview = dict(outcome.preview or {})
    intent = dict(preview.get("intent") or {})
    buttons = [dict(item) for item in preview.get("buttons") or ()]
    record["preview"] = {
        "capability": intent.get("capability"),
        "duration_seconds": intent.get("duration_seconds"),
        "target_user_id": intent.get("target_user_id"),
        "target_label": intent.get("target_label") or preview.get("target"),
        "price_xtr": preview.get("price_xtr"),
        "free": preview.get("free"),
        "buttons": buttons,
        "fingerprint": preview.get("fingerprint"),
        "text": outcome.text,
    }
    run.event("intake_preview", source="product_semantic",
              case=case.case_id,
              capability=intent.get("capability"),
              duration_seconds=intent.get("duration_seconds"),
              target_user_id=intent.get("target_user_id"),
              target_label=intent.get("target_label") or preview.get("target"),
              price_xtr=preview.get("price_xtr"),
              free=bool(preview.get("free")),
              buttons=[item.get("label") for item in buttons])

    ok = True
    ok &= run.check(f"{case.case_id}:capability",
                    expected=case.capability,
                    actual=intent.get("capability"))
    expected_duration = (int(case.duration_seconds)
                         if case.duration_seconds is not None else None)
    actual_duration = intent.get("duration_seconds")
    actual_duration = (int(actual_duration)
                       if actual_duration is not None else None)
    ok &= run.check(f"{case.case_id}:duration",
                    expected=expected_duration, actual=actual_duration)
    ok &= run.check(f"{case.case_id}:target",
                    expected=int(case.target_user_id),
                    actual=intent.get("target_user_id"))
    ok &= run.check(f"{case.case_id}:price", expected=int(case.price),
                    actual=int(preview.get("price_xtr") or 0))
    confirm_label = (buttons[0]["label"] if buttons else "")
    ok &= run.check(
        f"{case.case_id}:confirm_label",
        expected=("Начать голосование" if int(case.price) == 0
                  else "Подтвердить и оплатить"),
        actual=confirm_label)

    confirmed = await intake.confirm(
        user_id=actor, chat_id=chat_id, session_id=outcome.session_id,
        expected_fingerprint=str(preview.get("fingerprint") or ""))
    record["confirm"] = {
        "status": confirmed.status,
        "reason": confirmed.reason,
        "order_id": confirmed.order_id,
        "invoice_sent": bool(confirmed.invoice_sent),
        "free_authorized": bool(confirmed.free_authorized),
        "text": confirmed.text,
    }
    run.event("intake_confirm", source="product_semantic",
              case=case.case_id, status=confirmed.status,
              reason=confirmed.reason, order_id=confirmed.order_id,
              invoice_sent=bool(confirmed.invoice_sent),
              free_authorized=bool(confirmed.free_authorized))
    ok &= run.check(f"{case.case_id}:confirmed", expected=STATUS_PURCHASED,
                    actual=confirmed.status)
    if confirmed.status != STATUS_PURCHASED:
        record["fail"] = (f"confirm returned {confirmed.status}: "
                          f"{confirmed.reason}")
        run.event("semantic_case_result", source="check", case=case.case_id,
                  ok=False, reason=record["fail"])
        return CaseResult(case.case_id, case.text, False, record)

    order_id = str(confirmed.order_id)
    record["order_id"] = order_id
    if int(case.price) > 0:
        invoices = list(stack.session.invoices)
        invoice = invoices[-1] if invoices else {}
        payment = await stack.service.handle_successful_payment(
            payer_user_id=actor, chat_id=chat_id, currency="XTR",
            total_amount=int(invoice.get("amount") or 0),
            invoice_payload=str(invoice.get("payload") or ""),
            charge_id=f"charge:{case.case_id}",
            paid_at=stack.now, now=stack.now)
        record["payment"] = {
            "enqueued": bool(payment.enqueued),
            "amount_xtr": int(invoice.get("amount") or 0),
            "reason": payment.reason,
        }
        run.event("stars_payment", source="product_payment_boundary",
                  case=case.case_id, amount_xtr=int(invoice.get("amount") or 0),
                  enqueued=bool(payment.enqueued), reason=payment.reason)
        ok &= run.check(f"{case.case_id}:payment_enqueued", expected=True,
                        actual=bool(payment.enqueued))

    vote = await _publish_vote(stack, order_id)
    record["vote"] = {"vote_id": vote.vote_id, "poll_id": vote.poll_id}
    poll = stack.session.poll_snapshot(vote.poll_id)
    run.event("vote_published", source="product_lifecycle",
              case=case.case_id, vote_id=vote.vote_id,
              poll_id=vote.poll_id, question=poll.get("question"),
              closes_at=poll.get("closes_at"))

    for voter in case.yes_voters:
        await stack.cast(vote.vote_id, int(voter), votes.OPTION_YES)
    await _close_and_finalize_vote(stack, vote)

    row = stack.vote_store.get(vote.vote_id)
    result = dict(getattr(row, "result", {}) or {})
    record["vote_result"] = {
        "state": row.state,
        "yes": result.get("yes"),
        "no": result.get("no"),
        "approved": result.get("approved"),
        "effect_capability": result.get("effect_capability"),
        "effect_state": result.get("effect_state"),
        "effect_reason": result.get("effect_reason")
        or result.get("reason"),
    }
    run.event("vote_finalized", source="product_lifecycle",
              case=case.case_id, vote_id=row.vote_id, state=row.state,
              yes=result.get("yes"), no=result.get("no"),
              approved=result.get("approved"),
              effect_capability=result.get("effect_capability"),
              effect_state=result.get("effect_state"),
              effect_reason=(result.get("effect_reason")
                             or result.get("reason")))
    ok &= run.check(f"{case.case_id}:vote_executed",
                    expected=votes.VOTE_EXECUTED, actual=row.state)
    ok &= run.check(f"{case.case_id}:vote_approved", expected=True,
                    actual=bool(result.get("approved")))
    ok &= run.check(f"{case.case_id}:effect_capability",
                    expected=case.capability,
                    actual=result.get("effect_capability"))
    ok &= run.check(f"{case.case_id}:effect_applied", expected="applied",
                    actual=result.get("effect_state"))

    state = _user_state(stack, case.target_user_id)
    record["target_state"] = {
        "status": state.get("status"),
        "is_member": state.get("is_member"),
        "until_date": state.get("until_date"),
        "permissions": dict(state.get("permissions") or {}),
    }
    run.event("target_state", source="virtual_telegram",
              case=case.case_id, user_id=int(case.target_user_id),
              status=state.get("status"),
              until_date=state.get("until_date"),
              permissions=dict(state.get("permissions") or {}))
    ok &= run.check(f"{case.case_id}:target_status",
                    expected=case.final_status,
                    actual=state.get("status"))
    for permission, expected in case.permissions.items():
        ok &= run.check(f"{case.case_id}:perm:{permission}",
                        expected=bool(expected),
                        actual=(state.get("permissions") or {}).get(permission))

    order = stack.orders.store.get(order_id)
    record["order"] = {
        "status": getattr(order.status, "value", str(order.status)),
        "financial_state": getattr(
            getattr(order, "financial_state", None), "value",
            str(getattr(order, "financial_state", ""))),
    }
    run.check(f"{case.case_id}:order_delivered", expected="delivered",
              actual=record["order"]["status"])

    entries = list(stack.shop_store.entries_for_order(order_id))
    credited = sum(int(entry.amount_xtr) for entry in entries)
    record["ledger"] = {
        "entries": len(entries),
        "order_sum_xtr": credited,
        "balance_xtr": int(stack.shop_store.balance_xtr()),
    }
    if int(case.price) > 0:
        ok &= run.check(f"{case.case_id}:ledger_credit",
                        expected=int(case.price), actual=credited)
    else:
        # A zero price is a real free authorization: no Stars charge.
        ok &= run.check(f"{case.case_id}:ledger_unchanged", expected=0,
                        actual=credited)

    record["ok"] = bool(ok)
    run.event("semantic_case_result", source="check", case=case.case_id,
              ok=bool(ok), capability=intent.get("capability"),
              duration_seconds=actual_duration,
              target_user_id=intent.get("target_user_id"),
              order_id=order_id, status=record["order"]["status"])
    return CaseResult(case.case_id, case.text, bool(ok), record)


__all__ = [
    "CaseResult",
    "SemanticCase",
    "build_intake",
    "run_semantic_case",
    "seed_identity_directory",
]
