#!/usr/bin/env python3
"""Owner natural-ban acceptance on exact 6bc candidate (isolated virtual stand).

Natural owner message -> real Dispatcher/Direct L1 -> real moderation intake/
panel -> real confirm callback -> real order/vote lifecycle -> synthetic
PollAnswer ballots -> real moderation effect.  Telegram/Stars are virtual; the
product LLM is the real configured one.  No product file is modified.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ENV = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV:
    from dotenv import load_dotenv
    load_dotenv(ENV, override=False)

from services import shop_votes as votes  # noqa: E402
from services.shop_context import AccessSnapshot  # noqa: E402
from services.shop_catalog import ViewerContext  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    EmptyMemorySeam,
    PRODUCT_KEY,
    BOT_USERNAME,
    SemanticStack,
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
    seed_identity_directory,
    session_semantics,
)
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_CHAT,
    VirtualParticipant,
    restart,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402


class RecordingLLM:
    def __init__(self, client: Any) -> None:
        self.client = client
        self.calls: list[dict[str, Any]] = []
        self.case = ""

    @staticmethod
    def _last_user(messages: Any) -> str:
        for item in reversed(list(messages or [])):
            if isinstance(item, dict) and item.get("role") == "user":
                return str(item.get("content") or "")[:800]
        return ""

    def _record(self, method: str, started: float, raw: Any,
                messages: Any, kwargs: Mapping[str, Any]) -> None:
        self.calls.append({
            "case": self.case,
            "method": method,
            "step": str(kwargs.get("step") or ""),
            "module": str(kwargs.get("module") or ""),
            "purpose": str(kwargs.get("purpose") or ""),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "raw": str(raw or ""),
            "last_user": self._last_user(messages),
        })

    async def generate(self, messages, *args, **kwargs):
        started = time.monotonic()
        raw = await self.client.generate(messages, *args, **kwargs)
        self._record("generate", started, raw, messages, kwargs)
        return raw

    async def generate_with_metadata(self, messages, *args, **kwargs):
        started = time.monotonic()
        completion = await self.client.generate_with_metadata(
            messages, *args, **kwargs)
        self._record("generate_with_metadata", started,
                     getattr(completion, "text", ""), messages, kwargs)
        return completion

    async def generate_background(self, messages, *, purpose, **kwargs):
        started = time.monotonic()
        raw = await self.client.generate_background(
            messages, purpose=purpose, **kwargs)
        self._record("generate_background", started, raw, messages,
                     {"purpose": purpose, **kwargs})
        return raw

    async def close(self):
        return await self.client.close()

    def __getattr__(self, name):
        return getattr(self.client, name)


class StandAccessPort:
    """Stand identity source: the product owner id is the stand's owner.

    ``settings.ADMIN_USER_ID`` is the real product owner canon; only that id
    receives the owner-free viewer context.  This is not an ``admin_run`` flag
    or a client-supplied bypass.
    """

    def __init__(self, owner_id: int) -> None:
        self.owner_id = int(owner_id)

    async def snapshot(self, user_id: int, chat_id: int | None):
        uid = int(user_id)
        owner = uid == self.owner_id
        return AccessSnapshot(True, ViewerContext(
            user_id=uid, is_global_admin=owner, global_admin_acl=owner))


def participants(owner: int) -> list[VirtualParticipant]:
    return [
        VirtualParticipant(owner, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(7301, "member", first_name="Марина",
                           username="u7301"),
        VirtualParticipant(7302, "member", first_name="Олег",
                           username="u7302"),
        VirtualParticipant(7001, "member", first_name="U11", username="u11"),
        VirtualParticipant(7002, "member", first_name="U12", username="u12"),
        VirtualParticipant(7003, "member", first_name="U13", username="u13"),
        VirtualParticipant(7004, "member", first_name="U14", username="u14"),
        VirtualParticipant(7005, "member", first_name="U15", username="u15"),
        VirtualParticipant(7006, "member", first_name="U16", username="u16"),
        VirtualParticipant(7101, "member", first_name="Тони", username="toni1"),
        VirtualParticipant(7102, "member", first_name="Тони", username="toni2"),
        VirtualParticipant(7201, "left", first_name="U20", username="u20"),
        VirtualParticipant(7401, "member", first_name="Голос1",
                           username="voter1"),
        VirtualParticipant(7402, "member", first_name="Голос2",
                           username="voter2"),
        VirtualParticipant(7403, "member", first_name="Голос3",
                           username="voter3"),
        VirtualParticipant(30000, "bot", first_name="Бот",
                           username="adminbot"),
    ]


async def build_stand(work: Path, owner: int, llm: Any,
                      initial_star_balances: Mapping[int, int] | None = None,
                      catalog: Any = None) -> SemanticStack:
    """Build the real product graph with the stand's real owner identity."""
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services import shop_panel as panel
    from services.shop_moderation_intake import ShopModerationIntake
    from services.direct_chat_service import (
        DirectChatService, DirectChatThrottle)
    from services.summary_aliases import AliasResolver
    from tests.support.virtual_telegram_sim import build_stack

    people = participants(owner)
    stack_kwargs = dict(
        price=75, member_count=len(people), owner_id=owner,
        participants=tuple(people), seed=77, strict=True,
        access_port=StandAccessPort(owner),
        catalog=catalog)
    if initial_star_balances:
        # Newer harness revisions can seed virtual Stars balances.  The
        # exact 2.58.347 base support predates that optional seam; the
        # owner-free journey does not need it.
        stack_kwargs["initial_star_balances"] = dict(initial_star_balances)
    stack = await build_stack(work, **stack_kwargs)
    await seed_identity_directory(stack, people, chat_id=DEFAULT_CHAT)

    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm, db=stack.db)
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=stack.lifecycle)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    panel_handler._sessions = panel.SessionStore()
    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    return SemanticStack(
        stack=stack, intake=intake, direct=direct, llm=llm,
        participants=tuple(people), chat_id=int(DEFAULT_CHAT))


async def rewire_after_restart(sem: SemanticStack, llm: Any) -> SemanticStack:
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services import shop_panel as panel
    from services.shop_moderation_intake import ShopModerationIntake
    from services.direct_chat_service import (
        DirectChatService, DirectChatThrottle)
    from services.summary_aliases import AliasResolver

    stack = sem.stack
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm, db=stack.db)
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=stack.lifecycle)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    panel_handler._sessions = panel.SessionStore()
    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    return SemanticStack(
        stack=stack, intake=intake, direct=direct, llm=llm,
        participants=sem.participants, chat_id=sem.chat_id)


def set_vote_policy() -> None:
    """No-quorum majority for every new vote, 60 s poll window."""
    policy = votes.VotePolicy(poll_seconds=60, quorum=0)
    votes.vote_policy = lambda *a, **k: policy
    import services.shop_vote_lifecycle as lifecycle_module
    lifecycle_module.vote_policy = lambda *a, **k: policy


def _buttons(message: Mapping[str, Any] | None) -> list[dict[str, str]]:
    if not message:
        return []
    markup = message.get("reply_markup")
    rows = getattr(markup, "inline_keyboard", None) or []
    out = []
    for row in rows:
        for button in row:
            out.append({"text": str(getattr(button, "text", "") or ""),
                        "data": str(getattr(button, "callback_data", "") or "")})
    return out


def _all_messages(sem: SemanticStack) -> list[dict[str, Any]]:
    return [dict(item) for item in sem.stack.session.messages] + [
        dict(item) for item in sem.stack.session.rich_messages]


def _messages_between(sem: SemanticStack, before_count: int,
                      before_rich: int) -> list[dict[str, Any]]:
    out = [dict(item) for item in sem.stack.session.messages[before_count:]]
    out += [dict(item) for item in sem.stack.session.rich_messages[before_rich:]]
    return out


def _find_card(sem: SemanticStack, message_id: int | None
               ) -> dict[str, Any] | None:
    if not message_id:
        return None
    for source in (sem.stack.session.messages,
                   sem.stack.session.rich_messages):
        for item in reversed(source):
            if int(item.get("message_id") or 0) == int(message_id):
                return dict(item)
    return None


def _result_message_id(events: Sequence[Mapping[str, Any]]) -> int | None:
    for event in events:
        detail = str(event.get("detail") or "")
        for part in detail.split(";"):
            if part.startswith("message="):
                try:
                    return int(part.split("=", 1)[1])
                except (TypeError, ValueError):
                    return None
    return None


def _member_state(sem: SemanticStack, user_id: int) -> dict[str, Any]:
    state = sem.stack.session.member_state(user_id)
    return {"status": state.status, "is_member": bool(state.is_member),
            "until_date": int(state.until_date),
            "permissions": dict(state.permissions or {})}


def _order_snapshot(order: Any) -> dict[str, Any]:
    return {
        "order_id": str(getattr(order, "order_id", "")),
        "status": str(getattr(getattr(order, "status", None), "value",
                              getattr(order, "status", ""))),
        "financial_state": str(getattr(
            getattr(order, "financial_state", None), "value",
            getattr(order, "financial_state", ""))),
        "price_xtr": getattr(getattr(order, "price", None), "xtr", None),
    }


async def _publish_vote(sem: SemanticStack, order_id: str):
    for _ in range(8):
        await sem.stack.run_shop_worker()
        rows = sem.stack.vote_store.list_for_order(order_id)
        if rows:
            return rows[-1]
    return None


async def _close_vote(sem: SemanticStack, vote) -> None:
    poll = sem.stack.session.poll_snapshot(vote.poll_id)
    closes_at = int(poll.get("closes_at") or 0)
    current = int(sem.stack.clock["now"])
    sem.stack.advance(max(1, closes_at - current + 1))
    await sem.stack.run_vote_worker()
    row = sem.stack.vote_store.get(vote.vote_id)
    if row is not None and row.state not in (
            votes.VOTE_EXECUTED, votes.VOTE_REJECTED, votes.VOTE_EXPIRED,
            votes.VOTE_CANCELLED):
        await sem.stack.finalize(vote.vote_id)


async def run_preview_case(sem: SemanticStack, run: Any, *, case_id: str,
                          actor: int, text: str,
                          expected: Mapping[str, Any]) -> dict[str, Any]:
    """Send one natural message and record the actual card without confirming."""
    sem.llm.case = case_id
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.send_text(actor, text, run_log=run)
    replies = _messages_between(sem, before, before_rich)
    panel = sem.panel_session(actor)
    session_id = str(getattr(panel, "intake_session_id", "") or "")
    snapshot = (sem.session_snapshot_by_id(actor, session_id)
                if session_id else sem.session_snapshot(actor))
    observed = session_semantics(snapshot)
    panel_preview = dict(getattr(snapshot, "preview", None) or {})
    observed["owner_privilege"] = panel_preview.get("owner_privilege")
    observed["effective_price_xtr"] = panel_preview.get("effective_price_xtr")
    observed["base_price_xtr"] = panel_preview.get("base_price_xtr")
    observed["price_text"] = panel_preview.get("price_text")
    observed["authorization"] = panel_preview.get("authorization")
    observed["indefinite"] = bool(
        dict(getattr(snapshot, "intent", None) or {}).get("indefinite"))
    message_id = sem.preview_message_id(actor)
    card = _find_card(sem, message_id)
    confirm = sem.confirm_button(actor)
    cancel = sem.cancel_button(actor)
    record = {
        "case_id": case_id,
        "actor": actor,
        "text": text,
        "expected": dict(expected),
        "observed": observed,
        "panel_token": str(getattr(panel, "token", "") or ""),
        "panel_stage": str(getattr(panel, "stage", "") or ""),
        "preview_message_id": message_id,
        "card_text": (card or {}).get("text"),
        "card_buttons": _buttons(card),
        "confirm": confirm[1] if confirm else "",
        "cancel": cancel[1] if cancel else "",
        "replies": [{"message_id": m.get("message_id"),
                     "text": m.get("text"),
                     "buttons": _buttons(m)} for m in replies],
    }
    run.event("preview_recorded", source="executor", case=case_id,
              state=observed.get("state"), capability=observed.get("capability"),
              target=observed.get("target_user_id"),
              duration=observed.get("duration_seconds"),
              price=observed.get("price_xtr"),
              owner_privilege=observed.get("owner_privilege"))
    return record


async def confirm_and_execute(sem: SemanticStack, run: Any, *,
                             case_id: str, actor: int,
                             preview: Mapping[str, Any],
                             target_user_id: int,
                             yes_voters: Sequence[int] = (),
                             no_voters: Sequence[int] = ()) -> dict[str, Any]:
    """Click the actual current confirm button, pay if needed, vote, execute."""
    confirm = str(preview.get("confirm") or "")
    message_id = int(preview.get("preview_message_id") or 0)
    if not confirm or not message_id:
        return {"error": "no_confirm_callback"}
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.click(actor, confirm, message_id=message_id, run_log=run)
    after_click = _messages_between(sem, before, before_rich)
    session_id = str(preview.get("observed", {}).get("session_id") or "")
    snapshot = (sem.session_snapshot_by_id(actor, session_id)
                if session_id else sem.session_snapshot(actor))
    after = session_semantics(snapshot)
    order_id = str(getattr(snapshot, "order_id", "") or "")
    orders = sem.stack.shop_store.list_by_user(actor)
    record = {
        "case_id": case_id,
        "confirmed_state": after.get("state"),
        "order_id": order_id,
        "messages_after_confirm": [
            {"message_id": m.get("message_id"), "text": m.get("text")}
            for m in after_click],
        "orders_after_confirm": [_order_snapshot(o) for o in orders],
    }
    if not order_id:
        return {**record, "error": "no_order_after_confirm"}
    order = sem.stack.shop_store.get(order_id)
    if str(getattr(getattr(order, "financial_state", None), "value", "")) \
            == "awaiting_payment":
        # Owner-free must never need a Stars payment.  A paid order here is an
        # honest product failure, not something the executor pays.
        return {**record, "error": "owner_order_requires_payment"}
    vote = await _publish_vote(sem, order_id)
    record["vote_published"] = (None if vote is None else {
        "vote_id": vote.vote_id, "poll_id": vote.poll_id,
        "state": vote.state,
        "question": sem.stack.session.poll_snapshot(vote.poll_id).get("question"),
        "closes_at": sem.stack.session.poll_snapshot(vote.poll_id).get("closes_at"),
    })
    if vote is None:
        return {**record, "error": "no_vote_published"}
    for voter in yes_voters:
        await sem.stack.cast(vote.vote_id, int(voter), votes.OPTION_YES)
    for voter in no_voters:
        await sem.stack.cast(vote.vote_id, int(voter), votes.OPTION_NO)
    before_result = sem.bot_messages_count()
    before_result_rich = len(sem.stack.session.rich_messages)
    await _close_vote(sem, vote)
    # One more real lifecycle tick lets the existing pending-result delivery
    # finish; it is idempotent and must not create a second public message.
    await sem.stack.run_vote_worker()
    effect_clock = int(sem.stack.clock["now"])
    result_messages = _messages_between(
        sem, before_result, before_result_rich)
    vote_events = [dict(item) for item in sem.stack.vote_store.events(
        vote.vote_id)]
    row = sem.stack.vote_store.get(vote.vote_id)
    result = dict(getattr(row, "result", {}) or {})
    result_event = next(
        (e for e in vote_events
         if e.get("action") == "public_result_sent"), None)
    result_mid = (_result_message_id([result_event])
                  if result_event is not None else None)
    result_card = _find_card(sem, result_mid)
    record.update({
        "vote_state": row.state,
        "public_result_message_id": result_mid,
        "public_result_message": result_card,
        "vote_result": {
            "yes": result.get("yes"), "no": result.get("no"),
            "approved": result.get("approved"),
            "effect_capability": result.get("effect_capability"),
            "effect_state": result.get("effect_state"),
            "effect_reason": result.get("effect_reason")
            or result.get("reason"),
            "duration": result.get("duration"),
        },
        "result_messages": [
            {"message_id": m.get("message_id"), "text": m.get("text"),
             "reply_markup": bool(m.get("reply_markup"))}
            for m in result_messages],
        "public_result_sent_events": [
            e for e in vote_events if e.get("action") == "public_result_sent"],
        "effect_clock": effect_clock,
        "order": _order_snapshot(sem.stack.shop_store.get(order_id)),
        "ledger_entries": [
            {"amount_xtr": int(e.amount_xtr),
             "kind": str(getattr(e.kind, "value", e.kind))}
            for e in sem.stack.shop_store.entries_for_order(order_id)],
        "refunds": list(getattr(sem.stack.session, "star_refunds", {}).values()),
    })
    target_state = _member_state(sem, int(target_user_id))
    record["target_state"] = target_state
    record["until_minus_effect_clock"] = (
        int(target_state.get("until_date") or 0) - int(effect_clock)
        if int(target_state.get("until_date") or 0) > 0 else None)
    record["unban_calls"] = [
        dict(item) for item in sem.stack.session.unbanned
        if int(item.get("user_id") or 0) == int(target_user_id)]
    record["restricted_calls"] = [
        dict(item) for item in sem.stack.session.restricted
        if int(item.get("user_id") or 0) == int(target_user_id)]
    record["ban_calls"] = [
        dict(item) for item in sem.stack.session.banned
        if int(item.get("user_id") or 0) == int(target_user_id)
    ]
    return record


async def ask(sem: SemanticStack, run: Any, *, case_id: str, actor: int,
              text: str) -> dict[str, Any]:
    sem.llm.case = case_id
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.send_text(actor, text, run_log=run)
    replies = _messages_between(sem, before, before_rich)
    return {
        "case_id": case_id,
        "text": text,
        "messages": [{"message_id": m.get("message_id"),
                      "text": m.get("text")} for m in replies],
    }


def check(checks: list[dict[str, Any]], name: str, expected: Any,
          actual: Any, *, ok: bool | None = None) -> bool:
    passed = (expected == actual) if ok is None else bool(ok)
    checks.append({"name": name, "expected": expected, "actual": actual,
                   "ok": bool(passed)})
    return passed


async def run(args) -> dict[str, Any]:
    from config.settings import settings

    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "owner-natural-ban",
        "commit": args.commit,
        "product_root": args.product_root,
        "owner_identity": "settings.ADMIN_USER_ID",
        "owner_id_sha256": hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [],
        "cases": [],
    }
    cache = await load_product_config_cache()
    report["config_cache"] = cache is not None
    report["has_llm"] = has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "FAIL"
        report["error"] = "no product LLM configuration"
        return report
    client = build_product_llm()
    llm = RecordingLLM(client)
    report["model"] = model_identity(client)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    sem = await build_stand(
        work, owner, llm,
        initial_star_balances={7301: 10000, 7302: 10000, 7003: 10000,
                               7004: 10000})
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="owner-natural-ban", seed=args.seed,
        config={"mode": "semantic", "model": report["model"],
                "price_xtr": 75, "owner": "settings.ADMIN_USER_ID",
                "participants": [p.__dict__ for p in sem.participants]},
        expected=("owner natural ban without reply -> real L1 -> real preview/"
                  "owner-free -> confirm -> vote -> effect -> follow-up/restart"),
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    try:
        # --- finite ban (name target) ------------------------------------
        preview = await run_preview_case(
            sem, run, case_id="owner_ban_1h", actor=owner,
            text="Бот, забань U11 на час",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7001, "duration_seconds": 3600,
                      "free": True, "price_xtr": 0})
        report["cases"].append({"preview": preview})
        obs = preview["observed"]
        check(report["checks"], "ban1h_preview", "preview", obs.get("state"))
        check(report["checks"], "ban1h_capability", "ban",
              obs.get("capability"))
        check(report["checks"], "ban1h_target", 7001,
              obs.get("target_user_id"))
        check(report["checks"], "ban1h_duration", 3600,
              obs.get("duration_seconds"))
        check(report["checks"], "ban1h_price", 0, obs.get("price_xtr"))
        check(report["checks"], "ban1h_free", True, obs.get("free"))
        check(report["checks"], "ban1h_owner_privilege", True,
              obs.get("owner_privilege"))
        check(report["checks"], "ban1h_public_tariff", 75,
              obs.get("effective_price_xtr"))
        check(report["checks"], "ban1h_confirm_button", True,
              bool(preview.get("confirm")))
        check(report["checks"], "ban1h_cancel_button", True,
              bool(preview.get("cancel")))
        check(report["checks"], "ban1h_card_price_text", True,
              "Бесплатно" in str(preview.get("card_text") or ""))
        check(report["checks"], "ban1h_card_has_target", True,
              any(token in str(preview.get("card_text") or "")
                  for token in ("U11", "@u11")))

        executed = await confirm_and_execute(
            sem, run, case_id="owner_ban_1h", actor=owner,
            preview=preview, target_user_id=7001,
            yes_voters=(7401, 7402, 7403))
        report["cases"][-1]["executed"] = executed
        check(report["checks"], "ban1h_order", True,
              bool(executed.get("order_id")))
        check(report["checks"], "ban1h_vote_state", votes.VOTE_EXECUTED,
              executed.get("vote_state"))
        check(report["checks"], "ban1h_vote_approved", True,
              bool((executed.get("vote_result") or {}).get("approved")))
        check(report["checks"], "ban1h_vote_yes", 3,
              (executed.get("vote_result") or {}).get("yes"))
        check(report["checks"], "ban1h_vote_no", 0,
              (executed.get("vote_result") or {}).get("no"))
        check(report["checks"], "ban1h_effect_capability", "ban",
              (executed.get("vote_result") or {}).get("effect_capability"))
        check(report["checks"], "ban1h_effect_applied", "applied",
              (executed.get("vote_result") or {}).get("effect_state"))
        check(report["checks"], "ban1h_target_kicked", "kicked",
              (executed.get("target_state") or {}).get("status"))
        check(report["checks"], "ban1h_order_delivered", "delivered",
              (executed.get("order") or {}).get("status"))
        check(report["checks"], "ban1h_financial_admin_bypass",
              "admin_bypass", (executed.get("order") or {}).get(
                  "financial_state"))
        check(report["checks"], "ban1h_no_ledger", [], executed.get(
            "ledger_entries"))
        check(report["checks"], "ban1h_no_refunds", [], executed.get("refunds"))
        # Exactly one public result message and one ban call.
        result_msgs = [m for m in executed.get("result_messages", [])
                       if str(m.get("text") or "").strip()]
        check(report["checks"], "ban1h_public_result_sent_once", 1,
              len(executed.get("public_result_sent_events") or []))
        check(report["checks"], "ban1h_result_message_visible", True,
              bool(str((executed.get("public_result_message") or {}).get(
                  "text") or "").strip()))
        ban_calls = executed.get("ban_calls", [])
        check(report["checks"], "ban1h_one_ban_call", 1, len(ban_calls))
        ban_until = int(ban_calls[0].get("until_date") or 0) if ban_calls else 0
        # The product applies the term relative to the executor's clock; the
        # exact applied end is independently checked from duration and the
        # clock snapshot recorded at execution.
        target_state = executed.get("target_state") or {}
        check(report["checks"], "ban1h_until_date_bound", True,
              ban_until > 0 and target_state.get("until_date") == ban_until)
        check(report["checks"], "ban1h_duration_exact", 3600,
              executed.get("until_minus_effect_clock"))

        # --- follow-ups before restart -----------------------------------
        q1 = await ask(sem, run, case_id="ask_u11_before_restart",
                       actor=owner, text="Бот, что с U11?")
        report["cases"].append({"question": q1})
        q2 = await ask(sem, run, case_id="ask_banned_before_restart",
                       actor=owner, text="Бот, кто сейчас забанен?")
        report["cases"].append({"question": q2})
        for label, answer in (("u11", q1), ("list", q2)):
            texts = " ".join(str(m.get("text") or "")
                             for m in answer.get("messages", []))
            check(report["checks"], f"followup_{label}_answered", True,
                  bool(texts.strip()))
            check(report["checks"], f"followup_{label}_mentions_ban", True,
                  any(word in texts.lower() for word in
                      ("бан", "забан", "сидит", "огранич")))
        q1_text = " ".join(str(m.get("text") or "")
                          for m in q1.get("messages", []))
        check(report["checks"], "followup_u11_has_time", True,
              any(token in q1_text.lower() for token in
                  ("час", "мин", "до ", "осталось")))

        report["verdict"] = ("PASS" if all(item["ok"] for item in report["checks"])
                             else "FAIL")
        run.finish(report["verdict"],
                   virtual_state=sem.stack.session.export_state())
        return report
    finally:
        report["calls"] = llm.calls
        try:
            await asyncio.sleep(0.3)
        except Exception:
            pass
        try:
            await sem.close()
        except Exception:
            pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--product-root", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--seed", type=int, default=77)
    args = parser.parse_args()
    try:
        report = asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001 - honest crash evidence
        report = {"verdict": "FAIL", "error": f"{exc.__class__.__name__}: {exc}",
                  "traceback": traceback.format_exc()}
    Path(args.out).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "verdict": report.get("verdict"),
        "error": report.get("error", ""),
        "failed": [c["name"] for c in report.get("checks", [])
                   if not c["ok"]],
        "calls": len(report.get("calls", [])),
        "run": report.get("run_dir"),
    }, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
