#!/usr/bin/env python3
"""Isolated populated-group semantic checks for the shop checkout lifecycle.

Owner directive 2026-12-15 §§4–6.  Real product Dispatcher, panel handlers,
durable panel/intake stores, Direct L1/Writer and the real configured product
LLM are used over the existing virtual populated-Telegram stand.  Only the
external Telegram transport, persona override storage and virtual clock are
simulated.  The script never touches production runtime/DB and prints no
secret.

Run on a host with the product LLM env, e.g.:

    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \\
    PYTHONPATH=/path/to/candidate \\
    python scripts/run_shop_checkout_lifecycle_semantic.py \\
        --evidence-dir evidence/shop-checkout-ux-lifecycle-01/real-model
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover
        pass

from handlers import shop_panel as panel_handler
from handlers.direct_chat import setup_direct_chat
from handlers.shop_service_cancel import execute_service_request
from services import prompt_composer
from services import shop_personality_session as personality_session
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_personality_effect import (
    PersonalityEffect,
    set_default_effect,
)
from services.summary_aliases import AliasResolver
from tests.support import virtual_telegram_sim as vts
from tests.support.shop_catalog_factory import test_catalog
from tests.support.virtual_semantic import (
    BOT_USERNAME,
    EmptyMemorySeam,
    ProductLLMUnavailable,
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)
from tests.support.virtual_telegram_log import start_run
from scripts.run_shop_personality_group_semantic import (
    BUYER,
    OTHER,
    OWNER,
    BOT_ID,
    Driver,
    MemoryOverrides,
    OwnerFreeAccess,
    RecordingLLM,
    _check,
    _git_head,
    _start_shop_personality,
    _summarize_calls,
    _values,
)


class PausingRecordingLLM(RecordingLLM):
    """Record real calls and optionally hold an L1 response before delivery."""

    def __init__(self, real: Any) -> None:
        super().__init__(real)
        self.hold_next_l1 = False
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    def _begin_hold(self, kwargs) -> bool:
        hold = (str(kwargs.get("step") or "") == "l1_planner"
                and self.hold_next_l1)
        if hold:
            self.hold_next_l1 = False
            self.started.set()
        return hold

    async def generate(self, messages, **kwargs):
        hold = self._begin_hold(kwargs)
        result = await super().generate(messages, **kwargs)
        if hold:
            await self.release.wait()
        return result

    async def generate_with_metadata(self, messages, **kwargs):
        hold = self._begin_hold(kwargs)
        result = await super().generate_with_metadata(messages, **kwargs)
        if hold:
            await self.release.wait()
        return result

    async def _post(self, path, payload, **kwargs):
        hold = False
        if self.hold_next_l1 and isinstance(payload, dict):
            messages = list(payload.get("messages") or ())
            system = "\n".join(
                str(item.get("content") or "")
                for item in messages if isinstance(item, dict)
                and item.get("role") == "system")
            if "планировщик ответа (L1)" in system:
                hold = True
                self.hold_next_l1 = False
                self.started.set()
        response = await super()._post(path, payload, **kwargs)
        if hold:
            await self.release.wait()
        return response


class ViewerDriver(Driver):
    """Record participant actions in the durable virtual viewer run log."""

    def __init__(self, stack, chat_id: int, events: list[dict[str, Any]],
                 *, run_log: Any) -> None:
        super().__init__(stack, chat_id, events)
        self.run_log = run_log

    def message(self, user_id: int, text: str, *, message_id: int | None = None,
                reply_to: Message | None = None,
                message_thread_id: int | None = None) -> Message:
        msg = super().message(
            user_id, text, message_id=message_id, reply_to=reply_to,
            message_thread_id=message_thread_id)
        self.run_log.event(
            "user_message", source="virtual_participant",
            user_id=int(user_id), message_id=int(msg.message_id),
            text=str(text),
            reply_to_message_id=(int(reply_to.message_id)
                                 if reply_to else None),
            message_thread_id=message_thread_id)
        return msg

    async def click(self, user_id: int, data: str, *, card_id: int,
                    message_thread_id: int | None = None) -> None:
        await super().click(user_id, data, card_id=card_id,
                            message_thread_id=message_thread_id)
        self.run_log.event(
            "button_pressed", source="virtual_participant",
            user_id=int(user_id), message_id=int(card_id), data=str(data))


class Runtime:
    def __init__(self, stack, driver, recording, panel_store, events, *,
                 run_log: Any = None) -> None:
        self.stack = stack
        self.driver = driver
        self.recording = recording
        self.panel_store = panel_store
        self.events = events
        self.run_log = run_log
        self.chat_id = int(stack.session.chat_id)

    def now(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    async def restart_panel(self) -> None:
        """Process restart of panel/direct in-memory state; durable files stay."""
        path = self.panel_store._path if hasattr(self.panel_store, "_path") \
            else self._panel_path
        self.panel_store.close()
        clock = self.stack.clock
        self.panel_store = SQLitePanelDraftStore(
            path,
            now_fn=lambda: datetime.fromtimestamp(
                int(clock["now"]), tz=timezone.utc))
        panel_handler.setup_shop_panel(self.stack.service,
                                       store=self.panel_store)
        direct = DirectChatService(
            EmptyMemorySeam(), self.stack.db, self.recording,
            AliasResolver("{}"), bot_id=self.stack.bot.id,
            bot_username=BOT_USERNAME,
            throttle=DirectChatThrottle(100, 0.0), tool_router=None,
            pending_session=panel_handler.try_pending_session,
            service_request=execute_service_request)
        setup_direct_chat(direct, self.stack.bot.id, BOT_USERNAME)


async def _make_runtime(args: argparse.Namespace, llm: Any,
                        work_dir: Path, events: list[dict[str, Any]],
                        participants: tuple[vts.VirtualParticipant, ...], *,
                        scenario: str = "checkout-lifecycle"
                        ) -> Runtime:
    work_dir.mkdir(parents=True, exist_ok=True)
    members = {p.user_id: p.status for p in participants if not p.is_bot}
    chat_id = int(vts.DEFAULT_CHAT)
    catalog = test_catalog(
        _values(args.duration), chat_id=chat_id,
        migration_state="applied")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    panel_handler.reset_shop_panel_state()
    stack = await vts.build_stack(
        work_dir, price=0, member_count=len(participants),
        members=members, participants=participants, owner_id=OWNER,
        catalog=catalog, access_port=OwnerFreeAccess(OWNER),
        now=now, strict=False)
    chat_id = int(stack.session.chat_id)
    run_log = start_run(
        scenario=f"lp-checkout-{scenario}", seed=17,
        config={"chat_id": chat_id, "mode": "real-model",
                "participants": [
                    {"user_id": p.user_id, "name": p.display_name,
                     "username": p.username, "role": p.role}
                    for p in participants]},
        expected="abandoned checkout lifecycle, late results and "
                 "parallel/unusable participant isolation",
        version={"repo": str(Path(__file__).resolve().parent.parent),
                 "commit": args.commit or _git_head(), "tree": "",
                 "dirty": None})
    run_log.attach_session(stack.session)
    stack.run_log = run_log
    overrides = MemoryOverrides()

    async def _chat_override(cid, key):
        if key == personality_session.PERSONALITY_OVERRIDE_KEY:
            return await overrides.get(int(cid))
        return None

    prompt_composer._chat_override = _chat_override
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides,
        now_fn=lambda: stack.now)
    effect.order_lookup = stack.orders.store.get
    stack.effects.register(ProductKey.PERSONALITY, effect.handler)
    set_default_effect(effect)
    panel_path = str(work_dir / "panel-drafts.sqlite")
    panel_store = SQLitePanelDraftStore(
        panel_path,
        now_fn=lambda: datetime.fromtimestamp(
            int(stack.clock["now"]), tz=timezone.utc))
    panel_handler.setup_shop_panel(stack.service, store=panel_store)
    recording = PausingRecordingLLM(llm)
    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, recording, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(100, 0.0), tool_router=None,
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    driver = ViewerDriver(stack, chat_id, events, run_log=run_log)
    rt = Runtime(stack, driver, recording, panel_store, events,
                 run_log=run_log)
    rt._panel_path = panel_path
    return rt


async def _open_personality(driver: Driver, stack, user_id: int) -> Any:
    await driver.send_text(user_id, "/shop@adminbot")
    card = driver.find_button("sp:per")
    assert card is not None, "shop menu has no personality button"
    await driver.click(user_id, card[1], card_id=card[0])
    start = driver.find_button("sp:start:personality:")
    assert start is not None, "personality choice has no start button"
    await driver.click(user_id, start[1], card_id=start[0])
    session = panel_handler._sessions.get(int(stack.session.chat_id), user_id)
    assert session is not None, "no panel draft after start"
    return session


def _prompt_has_open_checkout(call: dict[str, Any]) -> bool:
    blob = "\n".join(str(m.get("content") or "")
                     for m in (call.get("messages") or [])
                     if isinstance(m, dict))
    return ("ОТКРЫТОЕ ОФОРМЛЕНИЕ" in blob
            or "Открытое оформление магазина" in blob)


def _reply_count(stack, chat_id: int) -> int:
    return len([item for item in stack.session.messages
                if int(item.get("chat_id") or 0) == chat_id
                and str(item.get("text") or "") not in ("", "panel")])


def _serialize_markup(markup: Any) -> list[list[dict[str, Any]]]:
    rows = getattr(markup, "inline_keyboard", None) or ()
    out: list[list[dict[str, Any]]] = []
    for row in rows:
        line: list[dict[str, Any]] = []
        for button in row:
            line.append({
                "text": str(getattr(button, "text", "") or ""),
                "callback_data": str(
                    getattr(button, "callback_data", "") or ""),
                "url": str(getattr(button, "url", "") or ""),
            })
        out.append(line)
    return out


def _capture_surface(stack) -> dict[str, Any]:
    cards = []
    messages = []
    for item in stack.session.messages:
        text = str(item.get("text") or "")
        markup = item.get("reply_markup")
        row = {
            "message_id": item.get("message_id"),
            "chat_id": item.get("chat_id"),
            "text": text,
        }
        if markup is not None:
            row["keyboard"] = _serialize_markup(markup)
            cards.append(row)
        messages.append({**row, "has_keyboard": markup is not None})
    return {"cards": cards, "messages": messages}


def _attach_surface(report: dict[str, Any], rt: Runtime) -> None:
    try:
        report["captured_surface"] = _capture_surface(rt.stack)
    except Exception as exc:      # noqa: BLE001 — evidence stays honest
        report["captured_surface_error"] = f"{type(exc).__name__}: {exc}"


def _sanitize_owner(value: Any, owner_id: int) -> Any:
    if isinstance(value, dict):
        return {str(k): _sanitize_owner(v, owner_id)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_owner(v, owner_id) for v in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return "owner-redacted" if value == owner_id else value
    if isinstance(value, str):
        token = str(owner_id)
        return value.replace(token, "owner-redacted") if token in value else value
    return value



async def _close_runtime(rt: Runtime) -> None:
    try:
        run_log = getattr(rt, "run_log", None)
        if run_log is not None:
            report = getattr(rt, "report", {}) or {}
            try:
                report["llm_calls"] = _summarize_calls(rt.recording.calls)
            except Exception:
                pass
            for c in report.get("checks") or ():
                run_log.check(
                    f"{report.get('name', 'checkout')}:{c.get('name')}",
                    expected=c.get("expected"), actual=c.get("actual"),
                    ok=bool(c.get("ok")))
            state = None
            try:
                state = rt.stack.session.export_state()
            except Exception:
                state = None
            run_log.finish(report.get("verdict", "FAIL"),
                           virtual_state=state,
                           notes=str(report.get("fail") or ""))
    except Exception:
        pass
    try:
        rt.panel_store.close()
    except Exception:
        pass
    try:
        await rt.stack.close()
    except Exception:
        pass
    from services import shop_panel as _panel_module
    panel_handler._sessions = _panel_module.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler._panel_service = None


async def _scenario_expiry_abandon_restart(args, llm, root: Path
                                           ) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {"name": "expiry_abandon_restart", "checks": checks,
                              "events": events}
    participants = (
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                               username=f"u{BUYER}"),
        vts.VirtualParticipant(OTHER, "member", first_name="Олег",
                               username=f"u{OTHER}"),
        vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                               username=BOT_USERNAME),
    )
    rt = await _make_runtime(args, llm, root / "expiry", events, participants,
                             scenario="expiry_abandon_restart")
    rt.report = report
    try:
        start = await _open_personality(rt.driver, rt.stack, OWNER)
        token = start.token
        prompt_id = start.session_message_id
        deadline = rt.panel_store.by_token_any(token).expires_at
        _check(checks, "open_prompt_shown", expected=True,
               actual=prompt_id is not None)
        _check(checks, "wait_default_three_minutes", expected=180,
               actual=int((deadline - rt.now()).total_seconds()))

        rt.recording.reset()
        await rt.driver.send_text(
            OTHER, f"@{BOT_USERNAME} коротко расскажи, что нового?")
        still = rt.panel_store.by_token_any(token)
        _check(checks, "other_participant_keeps_draft", expected=True,
               actual=bool(still is not None
                           and still.stage == "awaiting_description"))
        _check(checks, "other_participant_does_not_extend_wait", expected=True,
               actual=bool(still is not None and still.expires_at == deadline))
        _check(checks, "other_participant_gets_answer", expected=True,
               actual=bool(any(c["step"] == "l2_writer"
                               for c in rt.recording.calls)))

        rt.stack.advance(181)
        sweep = await panel_handler.sweep_shop_windows(now=rt.now())
        expired = rt.panel_store.by_token_any(token)
        _check(checks, "sweep_closes_abandoned_checkout", expected="expired",
               actual=str(getattr(expired, "stage", "")))
        _check(checks, "sweep_detaches_old_window", expected=None,
               actual=getattr(expired, "session_message_id", "missing"))
        _check(checks, "no_order_or_invoice_after_expiry", expected=[0, 0],
               actual=[len(rt.stack.orders.store.list_by_user(OWNER)),
                       len(rt.stack.session.invoices)])
        _check(checks, "expiry_sweep_timed_out", expected=1,
               actual=int(sweep.get("timed_out") or 0))

        await rt.restart_panel()
        rt.recording.reset()
        before_replies = _reply_count(rt.stack, rt.chat_id)
        await rt.driver.send_text(
            OWNER, f"@{BOT_USERNAME} как сам вообще?")
        l1_calls = [c for c in rt.recording.calls if c["step"] == "l1_planner"]
        _check(checks, "expired_not_in_l1_context", expected=False,
               actual=bool(any(_prompt_has_open_checkout(c) for c in l1_calls)))
        _check(checks, "ordinary_turn_answered_by_writer", expected=True,
               actual=_reply_count(rt.stack, rt.chat_id) > before_replies)
        after = rt.panel_store.by_token_any(token)
        _check(checks, "old_checkout_not_revived", expected="expired",
               actual=str(getattr(after, "stage", "")))
        active_now = panel_handler._sessions.get(rt.chat_id, OWNER)
        _check(checks, "no_new_draft_by_ordinary_message", expected=True,
               actual=bool(active_now is None
                           or (active_now.stage == "expired"
                               and active_now.token == token)))
        _check(checks, "still_no_order_or_invoice", expected=[0, 0],
               actual=[len(rt.stack.orders.store.list_by_user(OWNER)),
                       len(rt.stack.session.invoices)])

        fresh = await _open_personality(rt.driver, rt.stack, OWNER)
        _check(checks, "explicit_new_start_is_fresh", expected=True,
               actual=bool(fresh.token != token
                           and fresh.stage == "awaiting_description"))
        _check(checks, "old_token_stays_terminal", expected="expired",
               actual=str(getattr(rt.panel_store.by_token_any(token),
                                  "stage", "")))
        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-2500:]
        report["verdict"] = "FAIL"
        report["last_llm_calls"] = _summarize_calls(rt.recording.calls)
        return report
    finally:
        _attach_surface(report, rt)
        await _close_runtime(rt)


async def _scenario_answer_before_expiry_and_restart(args, llm, root: Path
                                                     ) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {"name": "answer_before_expiry_restart",
                              "checks": checks, "events": events}
    participants = (
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                               username=f"u{BUYER}"),
        vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                               username=BOT_USERNAME),
    )
    rt = await _make_runtime(args, llm, root / "before_expiry", events,
                             participants,
                             scenario="answer_before_expiry_restart")
    rt.report = report
    try:
        start = await _open_personality(rt.driver, rt.stack, OWNER)
        token = start.token
        rt.stack.advance(60)
        _check(checks, "still_open_after_one_minute", expected=True,
               actual=bool(rt.panel_store.by_token_any(token).stage
                           == "awaiting_description"))
        await rt.restart_panel()
        rt.recording.reset()
        await rt.driver.send_text(
            OWNER,
            "Ты спокойный библиотекарь, говоришь неспешно и с сухим юмором.")
        fresh = rt.panel_store.by_token_any(token)
        _check(checks, "description_continues_after_restart", expected=True,
               actual=bool(fresh is not None
                           and fresh.stage == "awaiting_content_confirm"))
        _check(checks, "description_saved", expected=True,
               actual=bool(fresh is not None and "библиотекарь" in fresh.description))
        _check(checks, "no_writer_for_checkout_answer", expected=0,
               actual=sum(1 for c in rt.recording.calls
                          if c["step"] == "l2_writer"))
        _check(checks, "no_order_before_confirmation", expected=0,
               actual=len(rt.stack.orders.store.list_by_user(OWNER)))
        _check(checks, "content_confirm_card_rendered", expected=True,
               actual=bool(rt.driver.latest_text_containing("Меняем личность")
                           is not None))
        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-2500:]
        report["verdict"] = "FAIL"
        report["last_llm_calls"] = _summarize_calls(rt.recording.calls)
        return report
    finally:
        _attach_surface(report, rt)
        await _close_runtime(rt)


async def _scenario_parallel_and_unusable(args, llm, root: Path
                                          ) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {"name": "parallel_and_unusable",
                              "checks": checks, "events": events}
    participants = (
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                               username=f"u{BUYER}"),
        vts.VirtualParticipant(OTHER, "member", first_name="Олег",
                               username=f"u{OTHER}"),
        vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                               username=BOT_USERNAME),
    )
    rt = await _make_runtime(args, llm, root / "parallel", events, participants,
                             scenario="parallel_and_unusable")
    rt.report = report
    try:
        draft_a = await _open_personality(rt.driver, rt.stack, BUYER)
        rt.stack.advance(100)
        draft_b = await _open_personality(rt.driver, rt.stack, OTHER)
        _check(checks, "two_parallel_drafts", expected=True,
               actual=bool(draft_a.token != draft_b.token
                           and rt.panel_store.by_token_any(draft_a.token)
                           and rt.panel_store.by_token_any(draft_b.token)))
        # Buyer A's wait expires; B (opened 100 s later) stays active.
        rt.stack.advance(90)
        sweep = await panel_handler.sweep_shop_windows(now=rt.now())
        a_after = rt.panel_store.by_token_any(draft_a.token)
        b_after = rt.panel_store.by_token_any(draft_b.token)
        _check(checks, "one_due_checkout_closes", expected="expired",
               actual=str(getattr(a_after, "stage", "")))
        _check(checks, "other_buyer_checkout_stays_open", expected=True,
               actual=bool(b_after is not None
                           and b_after.stage == "awaiting_description"))
        _check(checks, "sweep_only_own_timeout", expected=1,
               actual=int(sweep.get("timed_out") or 0))

        # Semantically unusable answers on B.  The model owns the semantic
        # classification: an unusable answer increments the durable guard,
        # while an ordinary/no-new-request reply may legitimately be handled
        # as normal chat.  Both must leave the checkout uncorrupted, and a
        # third consecutive unusable decision closes it without order/invoice.
        rt.recording.reset()
        unusable_inputs = ["абракадабра", "фывапролдж",
                           "щщщ-000-бвгд"]
        turns = []
        guard_counts = []
        for index, text in enumerate(unusable_inputs):
            current = rt.panel_store.by_token_any(draft_b.token)
            if current is not None and current.stage == "cancelled":
                break
            await rt.driver.send_text(OTHER, text)
            current = rt.panel_store.by_token_any(draft_b.token)
            guard = int((getattr(current, "clarify_guard", None)
                         or {}).get("count") or 0)
            guard_counts.append(guard)
            stage = str(getattr(current, "stage", ""))
            turns.append({
                "input": text,
                "stage": stage,
                "guard": dict(getattr(current, "clarify_guard", None) or {}),
                "l1": [str(c.get("response_text") or "")[:500]
                       for c in rt.recording.calls
                       if c["step"] == "l1_planner"][-1:],
            })
            _check(checks, f"unusable_turn_{index+1}_no_corruption",
                   expected=True,
                   actual=bool(current is not None
                               and not current.description
                               and stage in ("awaiting_description",
                                             "cancelled")))
            _check(checks, f"unusable_turn_{index+1}_no_order_or_invoice",
                   expected=[0, 0],
                   actual=[len(rt.stack.orders.store.list_by_user(OTHER)),
                           len(rt.stack.session.invoices)])
            nxt = rt.panel_store.by_token_any(draft_b.token)
            if nxt is not None and nxt.stage == "cancelled":
                break
        report["unusable_turns"] = turns
        closed = rt.panel_store.by_token_any(draft_b.token)
        final_stage = str(getattr(closed, "stage", ""))
        max_guard = max(guard_counts or [0])
        _check(checks, "model_semantically_recognizes_unusable",
               expected=True, actual=max_guard >= 1)
        _check(checks, "guard_counts_non_decreasing", expected=True,
               actual=all(b >= a for a, b in zip(guard_counts, guard_counts[1:])))
        if final_stage == "cancelled" or max_guard >= 3:
            _check(checks, "three_unusable_answers_close_checkout",
                   expected="cancelled", actual=final_stage)
        else:
            _check(checks, "fewer_unusable_answers_keep_checkout_open",
                   expected="awaiting_description", actual=final_stage)
        _check(checks, "unusable_no_order_or_invoice", expected=[0, 0],
               actual=[len(rt.stack.orders.store.list_by_user(OTHER)),
                       len(rt.stack.session.invoices)])
        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-2500:]
        report["verdict"] = "FAIL"
        report["last_llm_calls"] = _summarize_calls(rt.recording.calls)
        return report
    finally:
        _attach_surface(report, rt)
        await _close_runtime(rt)


async def _scenario_cancel_during_model_call(args, llm, root: Path
                                             ) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {"name": "cancel_during_model_call",
                              "checks": checks, "events": events}
    participants = (
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                               username=f"u{BUYER}"),
        vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                               username=BOT_USERNAME),
    )
    rt = await _make_runtime(args, llm, root / "cancel_call", events,
                             participants,
                             scenario="cancel_during_model_call")
    rt.report = report
    try:
        start = await _open_personality(rt.driver, rt.stack, OWNER)
        token = start.token
        prompt_id = start.session_message_id
        rt.recording.hold_next_l1 = True
        task = asyncio.create_task(rt.driver.send_text(
            OWNER, "Стань весёлым экскурсоводом по космосу."))
        await asyncio.wait_for(rt.recording.started.wait(), timeout=60)
        # Cancel while the real model response is still in flight.
        await rt.driver.click(OWNER, f"sp:x:{token}", card_id=prompt_id)
        cancelled = rt.panel_store.by_token_any(token)
        _check(checks, "cancelled_during_call", expected="cancelled",
               actual=str(getattr(cancelled, "stage", "")))
        rt.recording.release.set()
        await asyncio.wait_for(task, timeout=60)
        after = rt.panel_store.by_token_any(token)
        _check(checks, "late_result_does_not_revive", expected="cancelled",
               actual=str(getattr(after, "stage", "")))
        _check(checks, "late_result_not_written", expected="",
               actual=str(getattr(after, "description", "missing")))
        _check(checks, "late_result_no_order_or_invoice", expected=[0, 0],
               actual=[len(rt.stack.orders.store.list_by_user(OWNER)),
                       len(rt.stack.session.invoices)])
        _check(checks, "late_result_no_writer", expected=0,
               actual=sum(1 for c in rt.recording.calls
                          if c["step"] == "l2_writer"))
        _check(checks, "no_live_draft_left", expected=None,
               actual=panel_handler._sessions.get(rt.chat_id, OWNER))
        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-2500:]
        report["verdict"] = "FAIL"
        report["last_llm_calls"] = _summarize_calls(rt.recording.calls)
        return report
    finally:
        _attach_surface(report, rt)
        await _close_runtime(rt)


async def run_all(args: argparse.Namespace, llm: Any, root: Path
                  ) -> dict[str, Any]:
    scenarios = (
        ("expiry_abandon_restart", _scenario_expiry_abandon_restart),
        ("answer_before_expiry_restart",
         _scenario_answer_before_expiry_and_restart),
        ("parallel_and_unusable", _scenario_parallel_and_unusable),
        ("cancel_during_model_call", _scenario_cancel_during_model_call),
    )
    selected = str(getattr(args, "scenario", "") or "").strip()
    reports = []
    for name, scenario in scenarios:
        if selected and selected != name:
            continue
        reports.append(await scenario(args, llm, root))
    return {
        "verdict": "PASS" if all(r.get("verdict") == "PASS"
                                 for r in reports) else "FAIL",
        "scenarios": reports,
        "model": model_identity(llm),
        "candidate_commit": args.commit or _git_head(),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--duration", type=int, default=3600)
    parser.add_argument("--work-root", default="")
    parser.add_argument("--keep-work-root", action="store_true")
    parser.add_argument("--scenario", default="")
    return parser


def _write_report(args: argparse.Namespace, report: dict[str, Any]) -> None:
    if not args.evidence_dir:
        return
    out = Path(args.evidence_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Round-trip through JSON first so dataclasses/tuples become plain JSON
    # values, then redact the owner id recursively as a quoted string.  The
    # emitted artifact is always valid JSON (never textual substitution).
    plain = json.loads(json.dumps(report, ensure_ascii=False, default=str))
    clean = _sanitize_owner(plain, OWNER)
    (out / "real-model-checkout-lifecycle.json").write_text(
        json.dumps(clean, ensure_ascii=False, indent=2),
        encoding="utf-8")


async def _main(args: argparse.Namespace) -> int:
    cache = None
    root = Path(args.work_root) if args.work_root else Path(tempfile.mkdtemp(
        prefix="shop-checkout-lifecycle-", dir="/tmp"))
    root.mkdir(parents=True, exist_ok=True)
    try:
        try:
            cache = await load_product_config_cache()
        except Exception:
            cache = None
        if not has_product_llm():
            report = {"verdict": "SKIPPED",
                      "reason": "no_product_llm_config"}
            _write_report(args, report)
            print("SKIPPED: no effective product LLM configuration",
                  file=sys.stderr)
            return 2
        try:
            real_llm = build_product_llm()
        except ProductLLMUnavailable as exc:
            report = {"verdict": "SKIPPED", "reason": str(exc)}
            _write_report(args, report)
            print(f"SKIPPED: {exc}", file=sys.stderr)
            return 2
        report = await run_all(args, real_llm, root)
        report["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        report["work_root"] = str(root)
        _write_report(args, report)
        print(json.dumps({
            "verdict": report.get("verdict"),
            "scenarios": [
                {"name": s.get("name"), "verdict": s.get("verdict"),
                 "failed": [c["name"] for c in s.get("failed_checks") or ()]}
                for s in report.get("scenarios") or ()
            ],
        }, ensure_ascii=False))
        return 0 if report.get("verdict") == "PASS" else 1
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
        if not args.keep_work_root:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main(_parser().parse_args())))
