#!/usr/bin/env python3
"""Independent owner-free run on the populated virtual Telegram stand.

Real product: Dispatcher/intake/pricing/order/vote lifecycle/moderation effect
/SQLite ledger.  Only Telegram is virtual; the L1 transport is frozen (no model
key in this container).  Proves owner-free moderation and personality_vote:
one free price, no invoice/ledger fact, real poll, real vote, real effect.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from services import shop_votes as votes  # noqa: E402
import services.chat_access as chat_access_mod  # noqa: E402
from services.shop_moderation_intake import (  # noqa: E402
    STATUS_PREVIEW,
    STATUS_PURCHASED,
)
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack,
)
from tests.support.virtual_semantic_scenario import (  # noqa: E402
    _close_and_finalize_vote,
    _publish_vote,
    build_intake,
    seed_identity_directory,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from handlers.shop_votes import setup_shop_votes  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    ViewerContext,
)

TARGET_MUTE = 11
TARGET_MEDIA = 12
TARGET_FOREIGN = 13
BOT_ID = 30000
OUT = Path(os.environ.get(
    "EXEC_VIRTUAL_OUT",
    "/scratch/temp/epic-lp-final/virtual-46d43fe/owner-free"))
OUT.mkdir(parents=True, exist_ok=True)


class FrozenIntentLLM:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payloads.pop(0)


class OwnerAccess:
    """External ACL boundary: the synthetic owner is the trusted owner."""

    async def snapshot(self, user_id, chat_id):
        owner = int(user_id) == int(DEFAULT_OWNER)
        return AccessSnapshot(True, ViewerContext(
            user_id=int(user_id), is_global_admin=owner,
            global_admin_acl=owner, is_chat_admin=owner))


def payload(capability, *, mention=None, duration=None, proposal=None):
    body = {"capability": capability, "needs_clarification": False}
    if mention:
        body["target_mention"] = mention
    if duration is not None:
        body["duration_seconds"] = int(duration)
    if proposal:
        body["proposal_text"] = proposal
    return json.dumps(body, ensure_ascii=False)


async def main() -> int:
    # The trusted owner identity is the existing ADMIN_USER_ID canon; in this
    # isolated stand the synthetic owner plays that role (no client data).
    chat_access_mod.settings = SimpleNamespace(ADMIN_USER_ID=DEFAULT_OWNER)
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    votes.vote_policy = lambda *a, **k: policy
    import services.shop_vote_lifecycle as lifecycle_module
    lifecycle_module.vote_policy = lambda *a, **k: policy

    people = [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(TARGET_MUTE, "member", first_name="U11",
                           username="u11"),
        VirtualParticipant(TARGET_MEDIA, "member", first_name="U12",
                           username="u12"),
        VirtualParticipant(TARGET_FOREIGN, "member", first_name="U13",
                           username="u13"),
        VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                           username="adminbot"),
    ]
    run = start_run(
        scenario="owner-free-virtual-acceptance",
        seed=41,
        config={"chat_size": len(people), "mode": "deterministic",
                "poll_seconds": 600,
                "price_xtr": 75,
                "participants": [p.__dict__ for p in people]},
        expected=("owner sees one free price, no invoice/ledger fact; real "
                  "poll, ballots and effect for moderation and "
                  "personality_vote"),
        root=OUT / "evidence",
    )
    stack = None
    verdict = "FAIL"
    records = []
    try:
        stack = await build_stack(
            OUT, price=75, member_count=len(people), participants=people,
            seed=41, strict=True, access_port=OwnerAccess())
        run.attach_session(stack.session)
        stack.run_log = run
        await seed_identity_directory(stack, people)

        llm = FrozenIntentLLM([
            payload("mute", mention="U11", duration=3600),
            payload("personality_vote",
                    proposal="Говори коротко и по делу.",
                    duration=3600),
        ])
        intake = build_intake(stack, llm)
        setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)

        async def owner_case(case_id: str, product: str, text: str,
                             capability: str, target: int | None,
                             final_status: str | None):
            before_orders = len(stack.shop_store.list_by_user(DEFAULT_OWNER))
            run.event("user_message", source="virtual_participant",
                      user_id=DEFAULT_OWNER, name="Владелец", text=text)
            outcome = await intake.describe(
                user_id=DEFAULT_OWNER, chat_id=DEFAULT_CHAT,
                product_key=product, text=text)
            preview = dict(outcome.preview or {})
            buttons = [dict(b) for b in preview.get("buttons") or []]
            record = {
                "case_id": case_id,
                "product": product,
                "describe": outcome.status,
                "price_xtr": preview.get("price_xtr"),
                "effective_price_xtr": preview.get("effective_price_xtr"),
                "free": preview.get("free"),
                "owner_privilege": preview.get("owner_privilege"),
                "price_text": preview.get("price_text"),
                "buttons": buttons,
                "conditions": preview.get("conditions"),
                "text": outcome.text,
            }
            run.event("intake_preview", source="product_semantic",
                      case=case_id, status=outcome.status,
                      price_xtr=preview.get("price_xtr"),
                      effective_price_xtr=preview.get("effective_price_xtr"),
                      free=bool(preview.get("free")),
                      owner_privilege=bool(preview.get("owner_privilege")),
                      buttons=[b.get("label") for b in buttons])
            ok = True
            ok &= run.check(f"{case_id}:preview", expected=STATUS_PREVIEW,
                            actual=outcome.status)
            ok &= run.check(f"{case_id}:free", expected=True,
                            actual=bool(preview.get("free")))
            ok &= run.check(f"{case_id}:owner_privilege", expected=True,
                            actual=bool(preview.get("owner_privilege")))
            ok &= run.check(f"{case_id}:payable_zero", expected=0,
                            actual=int(preview.get("price_xtr") or 0))
            ok &= run.check(f"{case_id}:public_price_kept", expected=75,
                            actual=int(preview.get("effective_price_xtr") or 0))
            ok &= run.check(
                f"{case_id}:confirm_label",
                expected="Начать голосование",
                actual=(buttons[0]["label"] if buttons else ""))
            confirmed = await intake.confirm(
                user_id=DEFAULT_OWNER, chat_id=DEFAULT_CHAT,
                session_id=outcome.session_id,
                expected_fingerprint=str(preview.get("fingerprint") or ""))
            record["confirm"] = {
                "status": confirmed.status,
                "free_authorized": bool(confirmed.free_authorized),
                "invoice_sent": bool(confirmed.invoice_sent),
                "order_id": confirmed.order_id,
                "text": confirmed.text,
            }
            run.event("intake_confirm", source="product_semantic",
                      case=case_id, status=confirmed.status,
                      order_id=confirmed.order_id,
                      free_authorized=bool(confirmed.free_authorized),
                      invoice_sent=bool(confirmed.invoice_sent))
            ok &= run.check(f"{case_id}:purchased", expected=STATUS_PURCHASED,
                            actual=confirmed.status)
            order = (stack.shop_store.get(confirmed.order_id)
                     if confirmed.order_id else None)
            record["order"] = (None if order is None else {
                "status": order.status.value,
                "financial_state": order.financial_state.value,
                "payment": order.payment is not None,
                "actual_price_xtr": order.quote.actual_price_xtr,
                "authorization_source":
                    order.quote.authorization_source.value,
            })
            ok &= run.check(
                f"{case_id}:admin_bypass", expected="admin_bypass",
                actual=(order.financial_state.value if order else None))
            ok &= run.check(
                f"{case_id}:no_payment", expected=False,
                actual=bool(order.payment) if order else None)
            ok &= run.check(
                f"{case_id}:no_ledger", expected=[],
                actual=(stack.shop_store.entries_for_order(order.order_id)
                        if order else None))
            ok &= run.check(
                f"{case_id}:no_invoice", expected=[],
                actual=list(stack.session.invoices))
            ok &= run.check(
                f"{case_id}:order_count", expected=before_orders + 1,
                actual=len(stack.shop_store.list_by_user(DEFAULT_OWNER)))

            vote = await _publish_vote(stack, order.order_id)
            poll = stack.session.poll_snapshot(vote.poll_id)
            record["vote"] = {"vote_id": vote.vote_id,
                              "poll_id": vote.poll_id,
                              "question": poll.get("question"),
                              "options": poll.get("options")}
            run.event("vote_published", source="product_lifecycle",
                      case=case_id, vote_id=vote.vote_id,
                      poll_id=vote.poll_id, question=poll.get("question"),
                      options=poll.get("options"))
            for voter in (DEFAULT_OWNER, TARGET_MEDIA, TARGET_FOREIGN):
                await stack.cast(vote.vote_id, int(voter),
                                 votes.OPTION_YES)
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
                "effect_reason": (result.get("effect_reason")
                                  or result.get("reason")),
            }
            run.event("vote_finalized", source="product_lifecycle",
                      case=case_id, vote_id=row.vote_id, state=row.state,
                      yes=result.get("yes"), no=result.get("no"),
                      approved=result.get("approved"),
                      effect_capability=result.get("effect_capability"),
                      effect_state=result.get("effect_state"))
            ok &= run.check(f"{case_id}:vote_executed",
                            expected="executed", actual=row.state)
            ok &= run.check(f"{case_id}:vote_approved", expected=True,
                            actual=bool(result.get("approved")))
            if product == "personality_vote":
                writes = list(getattr(stack.persona, "writes", []))
                overrides = getattr(stack.persona, "overrides", "")
                record["persona"] = {
                    "writes": len(writes),
                    "overrides": overrides,
                    "has_proposal": "коротко" in str(overrides),
                }
                run.event("persona_applied", source="product_effect",
                          case=case_id, writes=len(writes),
                          overrides=str(overrides))
                ok &= run.check(f"{case_id}:persona_written",
                                expected=True, actual=len(writes) > 0)
                ok &= run.check(f"{case_id}:persona_contains_proposal",
                                expected=True,
                                actual="коротко" in str(overrides))
            else:
                ok &= run.check(f"{case_id}:effect_applied",
                                expected="applied",
                                actual=result.get("effect_state"))
            if target is not None:
                state_obj = (stack.session.member_state(TARGET_MUTE)
                             if case_id == "mute" else None)
                state = (None if state_obj is None else {
                    "status": state_obj.status,
                    "is_member": state_obj.is_member,
                    "until_date": state_obj.until_date,
                    "permissions": dict(state_obj.permissions),
                })
                if state is not None:
                    record["target_state"] = state
                    run.event("restriction_applied", source="virtual_telegram",
                              case=case_id, target=target, state=state)
                    ok &= run.check(
                        f"{case_id}:target_status",
                        expected=final_status,
                        actual=state.get("status"))
                    if case_id == "mute":
                        ok &= run.check(
                            f"{case_id}:cannot_send",
                            expected=False,
                            actual=state.get("permissions", {}).get(
                                "can_send_messages"))
            record["ok"] = bool(ok)
            records.append(record)
            run.event("owner_free_case_result", source="check",
                      case=case_id, ok=bool(ok))
            return bool(ok)

        ok1 = await owner_case(
            "mute", "moderation", "замуть U11 на час", "mute",
            TARGET_MUTE, "restricted")
        ok2 = await owner_case(
            "personality_vote", "personality_vote",
            "предложи новую личность: говори коротко и по делу",
            "personality_vote", None, None)
        verdict = "PASS" if (ok1 and ok2) else "FAIL"
        (OUT / "owner-free-record.json").write_text(
            json.dumps({"verdict": verdict, "records": records,
                        "run_id": run.run_id},
                       ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:        # noqa: BLE001 — durable FAIL evidence
        import traceback
        run.error(f"{exc.__class__.__name__}: {exc}")
        (OUT / "owner-free-record.json").write_text(
            json.dumps({"verdict": "FAIL", "error": str(exc),
                        "traceback": traceback.format_exc(),
                        "records": records},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        raise
    finally:
        run.finish(verdict, virtual_state=(
            stack.session.export_state() if stack else None))
        if stack is not None:
            await stack.close()
    print(json.dumps({"verdict": verdict, "run_id": run.run_id,
                      "records": records}, ensure_ascii=False))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
