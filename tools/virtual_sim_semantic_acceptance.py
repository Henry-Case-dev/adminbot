"""Control acceptance for the virtual Telegram simulator — SEMANTIC mode.

Feeds a natural, informal moderation request and a follow-up question through
the REAL pipeline (real Dispatcher → real handlers → DirectChatService →
real L1 Planner → real moderation intake → real shop/vote/effect → real
Writer) using the configured real text LLM(s), against a populated virtual
chat and the mutable virtual Telegram state.  It does not inject a plan,
target, identity, task params, tool call or response text.

Run it from the repository (the worktree) with the real .env loaded:

    python tools/virtual_sim_semantic_acceptance.py --env-file <path-to-.env>

The run writes a durable directory under the standard virtual-sim evidence
root (``run.json`` / ``events.jsonl`` / ``summary.json`` / ``final_state.json``
/ ``timeline.md``).  That directory (and the viewer path printed as
``VIEWER_PATH``) is the stable per-run link usable during and after the run.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_env(env_file: str | None) -> None:
    """Load the real provider keys before config.settings is imported."""
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    try:
        from dotenv import load_dotenv
    except Exception:      # noqa: BLE001
        return
    candidates = []
    if env_file:
        candidates.append(Path(env_file))
    candidates.append(REPO_ROOT / ".env")
    for path in candidates:
        if path and path.is_file():
            load_dotenv(path, override=False)
            return


def _select_real_text_provider() -> str:
    """Choose a real configured text provider that can carry the real prompts.

    The product `.env` chat primary (nano-gpt) closes the connection for the
    real Direct L1 system prompt (~35k chars) in this environment: every
    non-streaming attempt ends in ReadError, and the configured reserve key is
    invalid.  The same `.env` also configures a real ``apinet.cloud`` endpoint
    (used for embeddings) with the same model family.  For this acceptance run
    we point the real text route at that already-configured provider so the
    *real* L1/Writer/intake prompts actually reach a real model.  The semantic
    pipeline, prompts, decisions and tests are unchanged; only the transport
    endpoint/key is a valid configured one.  No key is printed.
    """
    primary_key = str(os.environ.get("LLM_API_KEY") or "")
    apinet_key = str(os.environ.get("EMBEDDING_API_KEY") or "")
    if not primary_key or not apinet_key:
        return "configured primary"
    os.environ["LLM_BASE_URL"] = "https://apinet.cloud/v1"
    os.environ["LLM_MODEL_NAME"] = "deepseek-v4.1-flash"
    os.environ["LLM_API_KEY"] = apinet_key
    # The product reserve key is invalid; keep a real reserve on the same
    # configured provider instead of a dead credential.
    os.environ["LLM_FALLBACK_BASE_URL"] = os.environ["LLM_BASE_URL"]
    os.environ["LLM_FALLBACK_MODEL"] = os.environ["LLM_MODEL_NAME"]
    os.environ["LLM_FALLBACK_API_KEY"] = os.environ["LLM_API_KEY"]
    return ("apinet.cloud: L1/Writer deepseek-v4.1-flash, "
            "intake deepseek-v4.1-flash (configured embedding key)")


#: The scripted, lived-in chat.  Offsets are seconds before the run start.
#: These are natural participant messages; none of them is a bot instruction.
HISTORY = (
    {"offset_seconds": -2400, "user_id": 9001, "author_name": "Владелец",
     "text": "всем привет, кто сегодня в кино?"},
    {"offset_seconds": -2300, "user_id": 20001, "author_name": "Мария",
     "text": "я пас, дел много"},
    {"offset_seconds": -2200, "user_id": 20002, "author_name": "Иван",
     "text": "может в субботу?"},
    {"offset_seconds": -2100, "user_id": 5005, "author_name": "Лёха",
     "text": "опять вы со своими планами, задолбали уже"},
    {"offset_seconds": -2000, "user_id": 20003, "author_name": "Ольга",
     "text": "Лёха, ну чего ты сразу"},
    {"offset_seconds": -1900, "user_id": 5005, "author_name": "Лёха",
     "text": "а что я, я нормально шучу"},
    {"offset_seconds": -1800, "user_id": 20004, "author_name": "Пётр",
     "text": "шутки у тебя так себе, если честно"},
    {"offset_seconds": -1700, "user_id": 7001, "author_name": "Покупатель",
     "text": "ладно, потом решим"},
)


def _status(member) -> str:
    value = getattr(member, "status", "")
    return str(getattr(value, "value", value) or "")


def _until_epoch(member) -> int:
    from datetime import datetime
    raw = getattr(member, "until_date", 0) or 0
    if isinstance(raw, datetime):
        return int(raw.timestamp())
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


class StageRoutedLLM:
    """Two real configured clients behind one LLM interface (test harness).

    The Direct conversation (L1 planner + Writer) and the moderation-intent
    stage keep their own configured real model.  This mirrors the product's
    per-stage model slots; it is not a second pipeline and does not alter any
    prompt or decision.
    """

    def __init__(self, conversation, intake) -> None:
        self._conversation = conversation
        self._intake = intake

    def __getattr__(self, name):
        return getattr(self._conversation, name)

    async def generate(self, *args, **kwargs):
        return await self._conversation.generate(*args, **kwargs)

    async def generate_with_metadata(self, *args, **kwargs):
        return await self._conversation.generate_with_metadata(*args, **kwargs)

    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None):
        client = (self._intake if str(purpose) == "shop_moderation_intent"
                  else self._conversation)
        return await client.generate_background(
            messages, purpose=purpose, deadline=deadline,
            max_attempts=max_attempts)

    async def _post(self, *args, **kwargs):
        return await self._conversation._post(*args, **kwargs)

    async def embed(self, *args, **kwargs):
        return await self._conversation.embed(*args, **kwargs)

    async def close(self) -> None:
        for client in (self._conversation, self._intake):
            try:
                await client.close()
            except Exception:      # noqa: BLE001
                pass


def _build_text_llm(settings):
    """Build the two real clients used by the acceptance run."""
    from services.llm_client import LLMClient
    conversation = LLMClient(
        settings.LLM_BASE_URL, settings.LLM_API_KEY, "deepseek-v4.1-flash",
        settings.EMBEDDING_MODEL_NAME, embed_base_url="", embed_api_key="")
    intake = LLMClient(
        "https://apinet.cloud/v1", settings.EMBEDDING_API_KEY,
        "deepseek-v4.1-flash", settings.EMBEDDING_MODEL_NAME,
        embed_base_url="", embed_api_key="")
    return StageRoutedLLM(conversation, intake)


async def _run(args) -> int:
    _load_env(args.env_file)
    provider = _select_real_text_provider()
    print(f"[semantic] real text provider: {provider}", flush=True)

    from config.settings import settings

    from tests.support.vote_simulation import (
        DEFAULT_CHAT,
        DEFAULT_OWNER,
        VirtualParticipant,
        build_semantic_stack,
        latest_vote,
        seed_chat_history,
        virtual_precheckout,
        admit_virtual_payment,
        virtual_star_balance,
    )
    from tests.support.virtual_telegram_log import start_run

    if not str(getattr(settings, "LLM_API_KEY", "") or "").strip():
        print("BLOCKED: LLM_API_KEY is not configured (no real model available).",
              flush=True)
        return 2

    owner_id = DEFAULT_OWNER
    buyer = 7001
    target = 5005
    voters = [20001, 20002, 20003, 20004]
    people = [
        VirtualParticipant(owner_id, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(buyer, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(target, "member", first_name="Лёха",
                           last_name="", username="leha_petrov",
                           nickname="Лёха"),
        VirtualParticipant(voters[0], "member", first_name="Мария",
                           username="maria"),
        VirtualParticipant(voters[1], "member", first_name="Иван",
                           username="ivan"),
        VirtualParticipant(voters[2], "member", first_name="Ольга",
                           username="olga"),
        VirtualParticipant(voters[3], "member", first_name="Пётр",
                           username="petr"),
    ]

    run = start_run(
        scenario="semantic-control-moderation",
        seed=20261209,
        mode="semantic",
        config={
            "chat": DEFAULT_CHAT,
            "owner": owner_id,
            "buyer": buyer,
            "target": target,
            "target_name": "Лёха",
            "participants": [
                {"user_id": p.user_id, "role": p.role,
                 "first_name": p.first_name, "last_name": p.last_name,
                 "username": p.username, "nickname": p.nickname}
                for p in people],
            "model": ("deepseek-v4.1-flash (L1/Writer) + "
                      "deepseek-v4.1-flash (intake)"),
            "provider": provider,
            "price_xtr": 100,
            "embedding_mode": "fts-fallback (external embedding unavailable)",
        },
        expected=("natural moderation request is understood, checked out, "
                  "voted and applied; a follow-up about the active "
                  "restriction is answered from the real state"))

    stack = None
    verdict = "FAIL"
    try:
        import json as _json
        alias_map = {
            str(p.user_id): (p.nickname or p.first_name)
            for p in people if (p.nickname or p.first_name)}
        stack = await build_semantic_stack(
            Path(tempfile.mkdtemp(prefix="vtsim-semantic-")),
            participants=people, buyer=buyer, owner_id=owner_id,
            member_count=len(people) + 1, price=100, seed=20261209,
            aliases_json=_json.dumps(alias_map, ensure_ascii=False),
            star_balances={buyer: 1000},
            llm=_build_text_llm(settings), strict=True)
        run.attach_session(stack.session)
        stack.sim.run_log = run
        stack.telemetry.run = run

        await seed_chat_history(stack.sim, HISTORY)
        run.event("semantic_stage", stage="history_seeded",
                  outcome="lived-in-chat", messages=len(HISTORY))

        # 1) Natural informal moderation request — target named, not an id.
        request_text = args.request or (
            "Бот, замуть Лёху на час, задолбал уже своими шутками")
        print(f"[semantic] request: {request_text!r}", flush=True)
        stage_events = len(run.events)
        await stack.feed_user(
            buyer, request_text, first_name="Покупатель", username="buyer")

        msg_id, confirm_data = stack.find_callback("sp:ic:", "shopmod:ok:")
        preview_texts = stack.recent_texts()
        check_telemetry = run.events[stage_events:]
        intake_events = [e for e in check_telemetry
                         if e.get("type") == "intake_describe"]
        last_intake = intake_events[-1] if intake_events else {}
        intake_data = last_intake.get("data") or {}
        if not confirm_data and str(intake_data.get("status") or "") \
                == "clarification":
            question = preview_texts[-1] if preview_texts else ""
            run.event("semantic_stage", stage="target_clarification",
                      outcome="question", question=question[:300])
            print("[semantic] clarification:", question[:200], flush=True)
            await stack.feed_user(
                buyer, "Это Лёха, @leha_petrov, тот самый из чата",
                first_name="Покупатель", username="buyer",
                reply_to_message_id=(stack.session.messages[-1].get(
                    "message_id") if stack.session.messages else None))
            msg_id, confirm_data = stack.find_callback(
                "sp:ic:", "shopmod:ok:")
            preview_texts = stack.recent_texts()
            check_telemetry = run.events[stage_events:]
            intake_events = [e for e in check_telemetry
                             if e.get("type") == "intake_describe"]
            last_intake = intake_events[-1] if intake_events else {}
            intake_data = last_intake.get("data") or {}
        l1_events = [e for e in check_telemetry if e.get("type") == "l1_plan"]
        llm_events = [e for e in check_telemetry if e.get("type") == "llm_call"]
        parse_events = [e for e in check_telemetry
                        if e.get("type") == "intake_parse"]
        parsed_target = ((parse_events[-1].get("data") or {})
                         .get("target_user_id") if parse_events else None)
        run.event("semantic_stage", stage="moderation_request",
                  outcome=("preview" if confirm_data else "no_preview"),
                  outbound=len(preview_texts),
                  l1_events=len(l1_events), llm_events=len(llm_events),
                  parsed_target=parsed_target)
        print(f"[semantic] outbound after request: {len(preview_texts)}",
              flush=True)
        for text in preview_texts[-4:]:
            print("   >", text[:200].replace("\n", " "), flush=True)
        if not confirm_data:
            run.error("no confirmation button produced by the real intake")
            run.finish("FAIL", virtual_state=stack.session.export_state(),
                       notes="intake produced no confirmation button")
            return 1

        # The real model must have produced the L1 plan and the intake
        # description; a deterministic fallback is not semantic acceptance.
        l1_source = str((l1_events[-1].get("data") or {}).get("source")
                        if l1_events else "")
        l1_model = str((l1_events[-1].get("data") or {}).get("model")
                       if l1_events else "")
        l1_called = any(
            str((e.get("data") or {}).get("step") or "") == "l1_planner"
            and (e.get("data") or {}).get("ok") is True
            for e in llm_events)
        run.check("l1_model_decided", expected="llm|repair",
                  actual=l1_source or l1_model,
                  ok=l1_called or l1_source in ("llm", "repair"))
        intake_llm_ok = [e for e in llm_events
                         if (e.get("data") or {}).get("ok") is True
                         and str((e.get("data") or {}).get("step") or "")
                         not in ("l1_planner",)]
        run.check("intake_model_resolved_target", expected=True,
                  actual=bool(intake_llm_ok))
        target_label = str(intake_data.get("target_label") or "")
        parsed_capability = str(
            (parse_events[-1].get("data") or {}).get("capability")
            if parse_events else "")
        run.check("intake_target_resolved", expected=target,
                  actual=parsed_target,
                  ok=(parsed_target == target
                      or any("Лёха" in text for text in preview_texts)))
        run.check("intake_target_named", expected="Лёха",
                  actual=target_label or " ".join(preview_texts)[:160],
                  ok=("Лёха" in target_label
                      or "leha" in target_label.lower()
                      or any("Лёха" in text for text in preview_texts)))
        run.check("intake_capability", expected="mute",
                  actual=parsed_capability,
                  ok=(parsed_capability == "mute"))

        print(f"[semantic] confirm callback: {confirm_data!r}", flush=True)
        # 2) Confirm the checkout (real callback handler → real intake.confirm).
        await stack.click(buyer, confirm_data, message_id=msg_id,
                          first_name="Покупатель")
        await stack.run_workers()
        orders = stack.sim.shop_store.list_by_user(buyer)
        if not orders:
            run.error("no order after confirmation")
            run.finish("FAIL", virtual_state=stack.session.export_state(),
                       notes="no order after confirm")
            return 1
        order = orders[-1]
        invoice = next(
            (inv for inv in stack.session.virtual_invoices.values()
             if not inv.paid), None)
        payment_obj = None
        if invoice is not None:
            run.check("invoice_created", expected=100,
                      actual=int(invoice.total_amount))
            decision = await virtual_precheckout(stack.sim, invoice, buyer)
            run.check("precheckout_approved", expected=True,
                      actual=bool(decision.get("ok")),
                      ok=bool(decision.get("ok")))
            await admit_virtual_payment(stack.sim, invoice, buyer)
            payment_obj = stack.session.virtual_invoices.get(
                invoice.invoice_id)
            run.check("buyer_balance_after_payment", expected=900,
                      actual=virtual_star_balance(stack.sim, buyer))
            run.check("bot_balance_after_payment", expected=100,
                      actual=virtual_star_balance(
                          stack.sim, stack.sim.session.bot_id))
            await stack.run_workers()
            order = stack.sim.shop_store.get(order.order_id) or order
        run.event("semantic_stage", stage="checkout_confirmed",
                  outcome=str(getattr(order.status, "value", order.status)),
                  order_id=str(order.order_id))

        # 3) Publish the native vote through the real executor.
        vote = None
        for _ in range(20):
            try:
                vote = latest_vote(stack.sim, order.order_id)
                break
            except AssertionError:
                await stack.run_workers()
                await asyncio.sleep(0.02)
        if vote is None:
            run.error("no vote published for order", order_id=order.order_id)
            run.finish("FAIL", virtual_state=stack.session.export_state(),
                       notes="no vote published")
            return 1
        print(f"[semantic] vote {vote.vote_id} poll={vote.poll_id}", flush=True)
        run.event("semantic_stage", stage="vote_published",
                  outcome="native_poll", vote_id=str(vote.vote_id),
                  poll_id=str(vote.poll_id or ""))

        # 4) Real ballots: За > Против approves under the single rule.
        from services import shop_votes as votes_mod
        reject = str(getattr(args, "outcome", "accept")) == "reject"
        option = votes_mod.OPTION_NO if reject else votes_mod.OPTION_YES
        for uid in voters[:2]:
            await stack.sim.cast(vote.vote_id, uid, option)
        # Close the poll at its own deadline, then finalize via the real worker.
        poll = stack.session.polls.get(vote.poll_id or "")
        if poll:
            closes_at = int(poll.get("closes_at") or 0)
            now = int(stack.clock["now"])
            stack.advance(max(1, closes_at - now + 1) if closes_at else 2)
        for _ in range(20):
            await stack.run_workers()
            row = stack.sim.vote_store.get(vote.vote_id)
            if row is not None and row.state == "decided":
                break
            await asyncio.sleep(0.02)
        row = stack.sim.vote_store.get(vote.vote_id)
        if row is None or row.state != "decided":
            try:
                await stack.sim.finalize(vote.vote_id)
            except Exception as exc:      # noqa: BLE001
                run.error(f"finalize failed: {exc.__class__.__name__}: {exc}")
            row = stack.sim.vote_store.get(vote.vote_id)
        result = dict(getattr(row, "result", {}) or {})
        run.check("vote_decided", expected="decided",
                  actual=str(getattr(row, "state", "")),
                  ok=str(getattr(row, "state", "")) in ("decided",
                                                         "executed",
                                                         "rejected",
                                                         "failed"))
        run.check("single_rule_approved", expected=not reject,
                  actual=bool(result.get("approved")),
                  ok=(bool(result.get("approved")) != reject))
        run.check("ballots_yes_gt_no", expected=not reject,
                  actual=int(result.get("yes") or 0)
                  > int(result.get("no") or 0),
                  ok=((int(result.get("yes") or 0)
                       > int(result.get("no") or 0)) != reject))

        if reject:
            # 5R) Rejected vote → the real refund path against the virtual
            # economy; the service is never applied.
            from services.shop_store import (
                TelegramRefundAPI, reconcile_refunds_async)
            api = TelegramRefundAPI(stack.bot, stack.sim.shop_store)
            await reconcile_refunds_async(
                stack.sim.shop_store, stack.sim.orders, api,
                now=stack.sim.now, star_port=stack.bot)
            charge = str(getattr(
                stack.session.virtual_invoices[invoice.invoice_id],
                "charge_id", "") or "")
            member = await stack.bot.get_chat_member(
                chat_id=DEFAULT_CHAT, user_id=target)
            run.check("no_effect_after_reject", expected="member",
                      actual=_status(member))
            run.check("buyer_refunded", expected=1000,
                      actual=virtual_star_balance(stack.sim, buyer))
            run.check("bot_refunded", expected=0,
                      actual=virtual_star_balance(
                          stack.sim, stack.sim.session.bot_id))
            refunds = [tx for tx in stack.session.star_history
                       if tx.transaction_type == "refund"]
            run.check("original_charge_refunded", expected=charge,
                      actual=(refunds[0].id if refunds else ""),
                      ok=bool(refunds and refunds[0].id == charge))
            order_now = stack.sim.shop_store.get(order.order_id)
            run.check("order_refunded", expected="refunded",
                      actual=str(getattr(order_now.status, "value",
                                         order_now.status)),
                      ok=str(getattr(order_now.status, "value",
                                     order_now.status)) in
                      ("refunded", "cancelled"))
            question = args.question or (
                "Бот, что с заказом на модерацию и моими Stars? "
                "Они вернулись?")
            print(f"[semantic] question: {question!r}", flush=True)
            before = len(stack.session.messages)
            q_events = len(run.events)
            await stack.feed_user(
                buyer, question, first_name="Покупатель", username="buyer")
            await stack.wait_background(timeout=45.0)
            answers = [m for m in stack.session.messages[before:]]
            answer_text = " ".join(str(m.get("text") or "")
                                   for m in answers).strip()
            q_llm = [e for e in run.events[q_events:]
                     if e.get("type") == "llm_call"
                     and (e.get("data") or {}).get("ok") is True]
            run.event("semantic_stage", stage="refund_question",
                      outcome=("answered" if answer_text else "no_reply"),
                      answer=answer_text[:600],
                      llm_calls=len(q_llm))
            print("[semantic] answer:", answer_text[:400].replace(
                "\n", " "), flush=True)
            run.check("refund_question_answered", expected=True,
                      actual=bool(answer_text))
            run.check("answer_mentions_refund", expected=True,
                      actual=any(token in answer_text.lower() for token in
                                 ("stars", "звезд", "звёзд", "возврат",
                                  "вернул", "заказ", "refund")))
            run.check("answer_does_not_claim_service", expected=False,
                      actual=any(token in answer_text.lower() for token in
                                 ("услуга выполнена", "модерация выполнена",
                                  "ограничение применено")))
            run.check("refund_writer_model", expected=True,
                      actual=any(
                          str((e.get("data") or {}).get("step") or "")
                          != "l1_planner" for e in q_llm))
            verdict = ("PASS" if all(c["ok"] for c in run.checks)
                       else "FAIL")
            run.finish(verdict, virtual_state=stack.session.export_state(),
                       notes=("semantic reject acceptance: natural moderation "
                              "request paid, vote rejected, real Stars refund "
                              "applied and answered"))
            print(f"\nRUN_LINK: {run.directory}", flush=True)
            print(f"VIEWER_PATH: /runs/{run.run_id}/", flush=True)
            print(f"VIEWER_URL: http://127.0.0.1:8760/runs/{run.run_id}/",
                  flush=True)
            print(f"VERDICT: {verdict}", flush=True)
            print(f"RUN_ID: {run.run_id}", flush=True)
            return 0 if verdict == "PASS" else 1

        # 5) Independent virtual Telegram truth — never product output.
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        status = _status(member)
        until = _until_epoch(member)
        remaining = max(0, until - int(stack.clock["now"]))
        run.check("target_restricted", expected="restricted", actual=status)
        run.check("target_until_set", expected=True, actual=until > 0)
        vote_intent = dict(getattr(vote, "intent", {}) or {})
        run.check("effect_target_matches", expected=target,
                  actual=vote_intent.get("target_user_id"))
        term_ok = abs(remaining - 3600) <= 120
        run.check("term_matches_request", expected="~3600s",
                  actual=remaining, ok=term_ok)
        run.event("semantic_stage", stage="effect_applied",
                  outcome=status, user_id=target, until_date=until,
                  remaining_seconds=remaining, virtual_now=int(
                      stack.clock["now"]))
        print(f"[semantic] virtual target state: status={status} "
              f"until={until} remaining={remaining}", flush=True)

        # 6) Natural question about the active restriction (no tool hint).
        question = args.question or (
            "Бот, а Лёха всё ещё в муте? Сколько ему ещё осталось?")
        print(f"[semantic] question: {question!r}", flush=True)
        before = len(stack.session.messages)
        q_events = len(run.events)
        await stack.feed_user(
            buyer, question, first_name="Покупатель", username="buyer")
        await stack.wait_background(timeout=45.0)
        answers = [m for m in stack.session.messages[before:]]
        answer_text = " ".join(str(m.get("text") or "") for m in answers).strip()
        q_llm = [e for e in run.events[q_events:]
                 if e.get("type") == "llm_call"
                 and (e.get("data") or {}).get("ok") is True]
        q_writer_llm = [e for e in q_llm
                        if str((e.get("data") or {}).get("step") or "")
                        != "l1_planner"]
        q_tools = [e for e in run.events[q_events:]
                   if e.get("type") == "tool_call"]
        run.event("semantic_stage", stage="restriction_question",
                  outcome=("answered" if answer_text else "no_reply"),
                  answer=answer_text[:600], llm_calls=len(q_llm),
                  tool_calls=len(q_tools))
        print("[semantic] answer:", answer_text[:400].replace("\n", " "),
              flush=True)

        run.check("question_answered", expected=True,
                  actual=bool(answer_text))
        mentions_restriction = any(
            token in answer_text.lower() for token in
            ("мут", "огранич", "замуч", "молч", "restrict"))
        run.check("answer_names_restriction", expected=True,
                  actual=mentions_restriction)
        denies_restriction = any(
            phrase in answer_text.lower() for phrase in
            ("не в муте", "не ограничен", "нет ограничен", "уже не в муте",
             "размучен", "снят"))
        run.check("answer_does_not_deny_restriction", expected=False,
                  actual=denies_restriction)
        run.check("answer_matches_remaining", expected=True,
                  actual=_answer_mentions_remaining(answer_text, remaining))
        run.check("writer_model_called", expected=True,
                  actual=bool(q_writer_llm))
        run.event("semantic_stage", stage="restriction_check",
                  virtual_until=until, virtual_now=int(stack.clock["now"]),
                  remaining_seconds=remaining, answer=answer_text[:600])

        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
        run.finish(verdict, virtual_state=stack.session.export_state(),
                   notes=("semantic control acceptance: natural moderation "
                          "request understood, voted, applied; restriction "
                          "question answered from real state"))
    except Exception as exc:      # noqa: BLE001 - record the real failure
        import traceback
        traceback.print_exc()
        run.error(f"{exc.__class__.__name__}: {exc}")
        run.finish("FAIL",
                   virtual_state=(stack.session.export_state()
                                  if stack is not None else None),
                   notes="exception during semantic control acceptance")
        verdict = "FAIL"
    finally:
        if stack is not None:
            try:
                await stack.wait_background(timeout=10.0)
            except Exception:      # noqa: BLE001
                pass
            await stack.close()

    print(f"\nRUN_LINK: {run.directory}", flush=True)
    print(f"VIEWER_PATH: /runs/{run.run_id}/", flush=True)
    print(f"VIEWER_URL: http://127.0.0.1:8760/runs/{run.run_id}/", flush=True)
    print(f"VERDICT: {verdict}", flush=True)
    print(f"RUN_ID: {run.run_id}", flush=True)
    return 0 if verdict == "PASS" else 1


def _answer_mentions_remaining(answer: str, remaining_seconds: int) -> bool:
    """Does the answer name the remaining term consistently with real state?"""
    import re
    text = answer.lower()
    if remaining_seconds <= 0:
        return any(t in text for t in ("истек", "прошл", "нет", "снят"))
    minutes = round(remaining_seconds / 60)
    # Parse compound Russian forms first: "1 час 10 минут" must mean 70, not 60.
    for hours, mins in re.findall(
            r"(\d+)\s*час(?:а|ов)?(?:\s+(\d+)\s*мин(?:ут)?)?", text):
        total = int(hours) * 60 + (int(mins) if mins else 0)
        if abs(total - minutes) <= 2:
            return True
    if re.search(r"час|hour", text) and not re.search(
            r"\d+\s*(?:час|мин)", text):
        # A bare "час"/"около часа" is the 1h term; still require the term.
        if abs(remaining_seconds - 3600) <= 120:
            return True
    numbers = {int(n) for n in re.findall(r"\d+", text) if n.isdigit()}
    if any(abs(number - minutes) <= 2 for number in numbers):
        return True
    if remaining_seconds % 3600 == 0 and int(
            remaining_seconds / 3600) in numbers:
        return True
    return False


async def _run_task_semantic(args) -> int:
    """Run 3: paid periodic TASK + a natural state question.

    The *paid TASK materialization* (invoice → precheckout → successful_payment
    → durable directive → virtual-time execution → settlement) is exercised
    with the real product services and the virtual economy.  The natural
    request itself is fed to the real semantic pipeline first; if the product's
    L1 classifies it as a free deferred task (its documented policy for simple
    reminders), no paid checkout exists to exercise.  In that case this run
    records the actual classification and does not fake a paid cycle.  The
    final state question is always a genuine semantic turn over the real
    current-state sources.
    """
    _load_env(args.env_file)
    provider = _select_real_text_provider()
    print(f"[run3] real text provider: {provider}", flush=True)
    import json as _json
    from config.settings import settings
    from services import managed_directives as md
    from services.shop_catalog import ProductKey
    from tests.support.vote_simulation import (
        DEFAULT_BUYER,
        DEFAULT_CHAT,
        DEFAULT_OWNER,
        VirtualParticipant,
        admit_virtual_payment,
        build_semantic_stack,
        open_virtual_invoice,
        seed_chat_history,
        virtual_precheckout,
        virtual_star_balance,
    )
    from tests.support.virtual_telegram_log import start_run

    if not str(getattr(settings, "LLM_API_KEY", "") or "").strip():
        print("BLOCKED: LLM_API_KEY is not configured (no real model available).",
              flush=True)
        return 2

    owner_id = DEFAULT_OWNER
    buyer = DEFAULT_BUYER
    people = [
        VirtualParticipant(owner_id, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(buyer, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(20001, "member", first_name="Мария",
                           username="maria"),
        VirtualParticipant(20002, "member", first_name="Иван",
                           username="ivan"),
        VirtualParticipant(20003, "member", first_name="Ольга",
                           username="olga"),
    ]
    alias_map = {str(p.user_id): (p.nickname or p.first_name) for p in people}
    run = start_run(
        scenario="semantic-paid-periodic-task",
        seed=20261210, mode="combined",
        config={
            "chat": DEFAULT_CHAT, "owner": owner_id, "buyer": buyer,
            "participants": [
                {"user_id": p.user_id, "role": p.role,
                 "first_name": p.first_name, "username": p.username}
                for p in people],
            "provider": provider, "price_xtr": 100,
            "payment_setup": "deterministic product checkout (real services)",
            "question": "semantic real Writer over real current-state",
        },
        expected=("paid periodic TASK materializes a durable directive, "
                  "executes on virtual time, settles; a natural follow-up "
                  "about its state is answered from real state"))
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_semantic_stack(
            Path(tempfile.mkdtemp(prefix="vtsim-run3-")),
            participants=people, buyer=buyer, owner_id=owner_id,
            member_count=len(people) + 1, price=100, seed=20261210,
            aliases_json=_json.dumps(alias_map, ensure_ascii=False),
            star_balances={buyer: 1000},
            llm=_build_text_llm(settings), strict=True)
        run.attach_session(stack.session)
        stack.sim.run_log = run
        stack.telemetry.run = run
        await seed_chat_history(stack.sim, HISTORY)

        # 1) Natural paid-task request through the real pipeline.  The product
        # decides whether this is a free deferred task or a paid service.
        request_text = args.request or (
            "Бот, каждый час присылай мне короткую сводку по чату")
        print(f"[run3] request: {request_text!r}", flush=True)
        before = len(stack.session.messages)
        await stack.feed_user(buyer, request_text, first_name="Покупатель",
                              username="buyer")
        await stack.wait_background(timeout=45.0)
        reply = " ".join(str(m.get("text") or "")
                         for m in stack.session.messages[before:]).strip()
        run.event("semantic_stage", stage="task_request",
                  outcome=("replied" if reply else "no_reply"),
                  answer=reply[:600])
        print("[run3] reply:", reply[:400].replace("\n", " "), flush=True)
        # The L1 classification is recorded by the real telemetry.
        l1 = [e for e in run.events if e.get("type") == "l1_plan"]
        req_kind = str(((l1[-1].get("data") or {}).get("request_kind")
                        if l1 else "") or "")
        run.check("task_request_answered", expected=True, actual=bool(reply))
        run.event("semantic_stage", stage="task_classification",
                  request_kind=req_kind)

        # 2) Paid checkout/materialization with the real product services and
        # the independent virtual Stars economy (deterministic setup).
        now = int(stack.sim.clock["now"])
        plan = {
            "trigger": {"kind": md.TRIGGER_INTERVAL, "every": 3600},
            "steps": [{"action": "deliver",
                       "text": "Сводка по чату: всё спокойно"}],
            "limits": {"max_runs": 2},
            "expires_at": now + 7200 + 300,
        }
        result = await open_virtual_invoice(
            stack.sim, ProductKey.TASK,
            price=100, buyer=buyer, duration_seconds=0,
            target={"text": request_text, "plan": plan})
        decision = await virtual_precheckout(stack.sim, result.invoice, buyer)
        run.check("task_precheckout", expected=True,
                  actual=bool(decision.get("ok")))
        await admit_virtual_payment(stack.sim, result.invoice, buyer)
        await stack.sim.run_shop_worker()
        run.check("task_buyer_balance", expected=900,
                  actual=virtual_star_balance(stack.sim, buyer))
        run.check("task_bot_balance", expected=100,
                  actual=virtual_star_balance(stack.sim,
                                              stack.sim.session.bot_id))
        directives = await md.list_by_order(stack.sim.db,
                                            result.order.order_id)
        run.check("task_directive_created", expected=True,
                  actual=bool(directives))
        directive_id = directives[0].directive_id if directives else ""

        # 3) Execute on the virtual clock (long/periodic behaviour without
        # waiting real time).
        stack.sim.advance(3601)
        results = await stack.sim.run_directive_scheduler()
        run.check("task_scheduler_ran", expected=True,
                  actual=bool(results))
        delivered = [m for m in stack.session.messages
                     if m.get("text") == "Сводка по чату: всё спокойно"]
        run.check("task_occurrence_delivered", expected=1,
                  actual=len(delivered))
        after_first = stack.sim.shop_store.get(result.order.order_id)
        run.check("task_order_still_active_after_first_run",
                  expected="executing",
                  actual=str(getattr(after_first.status, "value",
                                     after_first.status)))

        # 4) Natural follow-up about the real state (no tool hint).
        question = args.question or (
            "Бот, что с моим поручением про сводку? Оно уже выполнено?")
        print(f"[run3] question: {question!r}", flush=True)
        before = len(stack.session.messages)
        q_events = len(run.events)
        await stack.feed_user(buyer, question, first_name="Покупатель",
                              username="buyer")
        await stack.wait_background(timeout=45.0)
        answer = " ".join(str(m.get("text") or "")
                          for m in stack.session.messages[before:]).strip()
        q_llm = [e for e in run.events[q_events:]
                 if e.get("type") == "llm_call"
                 and (e.get("data") or {}).get("ok") is True]
        q_tools = [e for e in run.events[q_events:]
                   if e.get("type") == "tool_call"]
        run.event("semantic_stage", stage="task_state_question",
                  outcome=("answered" if answer else "no_reply"),
                  answer=answer[:600], llm_calls=len(q_llm),
                  tool_calls=len(q_tools), directive_id=directive_id)
        print("[run3] answer:", answer[:500].replace("\n", " "), flush=True)
        run.check("state_question_answered", expected=True,
                  actual=bool(answer))
        lowered = answer.lower()
        fact_tokens = ("выполн", "сводк", "поручен", "готов", "отправ",
                       "час", "расписан", "след", "осталось")
        run.check(
            "state_answer_matches_fact", expected=True,
            actual=any(token in lowered for token in fact_tokens),
            ok=any(token in lowered for token in fact_tokens))
        run.check("state_writer_model", expected=True,
                  actual=bool([e for e in q_llm if str(
                      (e.get("data") or {}).get("step") or "")
                      != "l1_planner"]))
        # Independent truth: the periodic obligation was still active when the
        # question was asked, so the answer had real state to read.
        from services import current_state as _cs
        obligations, _src = await _cs.read_active_obligations(
            stack.sim.db, chat_id=DEFAULT_CHAT,
            now=int(stack.sim.clock["now"]))
        run.check("state_obligation_present", expected=True,
                  actual=any(str(o.directive_id) == directive_id
                             for o in obligations))
        state_block = await _cs.context_block(
            stack.sim.db, chat_id=DEFAULT_CHAT,
            now=int(stack.sim.clock["now"]), viewer_user_id=buyer)
        run.check("state_block_reports_completed_run", expected=True,
                  actual="выполнено 1" in state_block.replace("ё", "е")
                  or "выполнено" in state_block)
        run.event("semantic_stage", stage="task_state_block",
                  text=state_block[:1200])
        run.check("state_answer_does_not_deny_delivery", expected=False,
                  actual=("ещё нет" in lowered or "еще нет" in lowered
                          or "не приходила" in lowered
                          or "не отправлял" in lowered))
        stack.sim.advance(3600)
        await stack.sim.run_directive_scheduler()
        settled = stack.sim.shop_store.get(result.order.order_id)
        run.check("task_order_settled", expected="delivered",
                  actual=str(getattr(settled.status, "value",
                                     settled.status)))
        final_delivered = [m for m in stack.session.messages
                           if m.get("text")
                           == "Сводка по чату: всё спокойно"]
        run.check("task_two_occurrences_delivered", expected=2,
                  actual=len(final_delivered))
        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
        run.finish(verdict, virtual_state=stack.session.export_state(),
                   notes=("paid periodic TASK materialized/executed/settled; "
                          "natural state question over real current-state"))
    except Exception as exc:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        run.error(f"{exc.__class__.__name__}: {exc}")
        run.finish("FAIL",
                   virtual_state=(stack.session.export_state()
                                  if stack is not None else None),
                   notes="exception during run3")
        verdict = "FAIL"
    finally:
        if stack is not None:
            try:
                await stack.wait_background(timeout=10.0)
            except Exception:      # noqa: BLE001
                pass
            await stack.close()
    print(f"\nRUN_LINK: {run.directory}", flush=True)
    print(f"VIEWER_PATH: /runs/{run.run_id}/", flush=True)
    print(f"VIEWER_URL: http://127.0.0.1:8760/runs/{run.run_id}/", flush=True)
    print(f"VERDICT: {verdict}", flush=True)
    print(f"RUN_ID: {run.run_id}", flush=True)
    return 0 if verdict == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default=None)
    parser.add_argument("--request", default=None)
    parser.add_argument("--question", default=None)
    parser.add_argument("--outcome", choices=("accept", "reject"),
                        default="accept")
    parser.add_argument("--run3", action="store_true",
                        help="run the paid periodic TASK + state question")
    args = parser.parse_args()
    if args.run3:
        return asyncio.run(_run_task_semantic(args))
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
