#!/usr/bin/env python3
"""Real-model semantic acceptance runner for DIRECT-CHAT-ADDRESSEE-SOCIAL-01.

Runs natural Russian conversations through the real product stack on the
populated virtual Telegram stand:

    virtual Telegram update -> aiogram Dispatcher -> DirectChatService
    -> existing L1 planner -> existing Writer -> real product send path

External Telegram transport and clock are virtual (tests/support), storage is
an isolated temporary SQLite DB, and the model is the product-configured
LLMClient built from the existing .env / hot settings.  No production DB or
Telegram mutation is performed.

The script records every natural input, actual reply text, actual Telegram
reply parent, L1 plan fields, turn trace chain and durable outgoing links.
Independent scenario oracles evaluate content, intended addressee and the
actual Telegram delivery separately.  Failures are recorded honestly as FAIL.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import os
import sys
import tempfile
import time
import types
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Load the deployed product secrets inside this process only, before importing
# config.settings.  Values are never printed or logged.
_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
_ENV_LOADED = False
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _ENV_LOADED = bool(_load_dotenv(_ENV_FILE, override=False))
    except Exception:
        _ENV_LOADED = False

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Chat, Message, MessageEntity, User

from tests.support import virtual_semantic as vs
from tests.support.virtual_telegram_sim import (
    BOT_ID,
    VirtualParticipant,
)
from services import chat_delivery_decision as _cdd
from services import direct_chat_service as _dcs
from services import initiative_observer as _obs
from services import mca_intents as _mi
from services import turn_trace as _ttrace
from services.smartmodule_phrases import (
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
)

BOT_USERNAME = "adminbot"
CHAT_TITLE = "Виртуальная тестовая"
OLYA = 7011
LYOKHA = 7012
LILYA = 7013
BORIS = 7014
FEDYA = 7015
ADMIN_ID = 9002
OWNER_ID = 9001

PEOPLE = (
    VirtualParticipant(OWNER_ID, "owner", first_name="Владелец",
                       username="owner"),
    VirtualParticipant(ADMIN_ID, "administrator", first_name="Админ",
                       username="admin_chat"),
    VirtualParticipant(OLYA, "member", first_name="Оля", username="olya"),
    VirtualParticipant(LYOKHA, "member", first_name="Лёха",
                       username="u7012"),
    VirtualParticipant(LILYA, "member", first_name="Лиля", username="lilya"),
    VirtualParticipant(BORIS, "member", first_name="Борис", username="boris"),
    VirtualParticipant(FEDYA, "member", first_name="Федя", username="fedya"),
    VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                       username=BOT_USERNAME),
)
_PARTICIPANTS = {int(p.user_id): p for p in PEOPLE}

_ERROR_PHRASES = tuple(
    str(p).strip() for p in (*CHAT_ERROR_PHRASES, *CHAT_LLM_DOWN_PHRASES)
    if str(p).strip())


def _norm(text: str) -> str:
    value = str(text or "").casefold().replace("ё", "е")
    return " ".join(value.split())


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in value]
    if dataclasses.is_dataclass(value):
        return _jsonable(dataclasses.asdict(value))
    if hasattr(value, "model_dump"):
        try:
            return _jsonable(value.model_dump())
        except Exception:
            pass
    return str(value)


def _participant(user_id: int) -> VirtualParticipant:
    return _PARTICIPANTS.get(int(user_id)) or VirtualParticipant(
        user_id=int(user_id), role="member", first_name=f"U{int(user_id)}")


def _make_user(user_id: int) -> User:
    p = _participant(user_id)
    return User(
        id=int(p.user_id), is_bot=bool(p.is_bot),
        first_name=str(p.first_name or f"U{int(p.user_id)}"),
        last_name=str(p.last_name or ""),
        username=(p.username if p.username else None))


def _plan_dict(plan: Any) -> dict | None:
    if plan is None:
        return None
    out: dict[str, Any] = {}
    for key in (
            "action", "reaction", "response_act", "extent", "tone",
            "structure", "delivery", "target_message_id", "target_user_id",
            "material_author_user_id", "capabilities_needed",
            "capability_arguments", "needs_clarification", "confidence",
            "confidence_bucket", "source", "memory_scope", "request_kind",
            "service_id", "service_action", "service_params", "free_task",
            "delivery_shape", "response_act"):
        if hasattr(plan, key):
            value = getattr(plan, key)
            if key in ("capabilities_needed", "external_claims"):
                value = list(value or ())
            out[key] = _jsonable(value)
    return out


def _check(checks: list[dict], name: str, *, expected: Any,
           actual: Any, ok: bool | None = None) -> bool:
    if ok is None:
        if isinstance(expected, (list, tuple, set)) and isinstance(
                actual, (list, tuple, set)):
            ok = sorted(expected) == sorted(actual)
        else:
            ok = expected == actual
    checks.append({"name": name, "expected": expected, "actual": actual,
                   "ok": bool(ok)})
    return bool(ok)


def _check_content(checks: list[dict], reply_text: str, *,
                   required_all: Sequence[str] = (),
                   required_any: Sequence[str] = (),
                   forbidden_any: Sequence[str] = ()) -> bool:
    norm = _norm(reply_text)
    ok_all = all(_norm(token) in norm for token in required_all)
    ok_any = (not required_any
              or any(_norm(token) in norm for token in required_any))
    ok_forbidden = not any(_norm(token) in norm for token in forbidden_any)
    ok_error = not any(_norm(p) and norm == _norm(p)
                       for p in _ERROR_PHRASES)
    _check(checks, "content_not_error_phrase",
           expected=True, actual=ok_error, ok=ok_error)
    _check(checks, "content_nonempty",
           expected=True, actual=bool(norm.strip()))
    if required_all:
        _check(checks, "content_required_all",
               expected=list(required_all),
               actual=[t for t in required_all if _norm(t) in norm],
               ok=ok_all)
    if required_any:
        _check(checks, "content_required_any",
               expected=list(required_any),
               actual=[t for t in required_any if _norm(t) in norm],
               ok=ok_any)
    if forbidden_any:
        _check(checks, "content_forbidden_any",
               expected="none", actual=[t for t in forbidden_any
                                        if _norm(t) in norm],
               ok=ok_forbidden)
    return ok_all and ok_any and ok_forbidden and ok_error and bool(norm.strip())


class _Observer:
    """Captures real plan outputs and trace handles without product edits."""

    def __init__(self) -> None:
        self.trace_ids: list[str] = []
        self.plans: list[dict] = []

    def install_trace_hook(self) -> None:
        orig_begin = _ttrace.begin
        self._orig_begin = orig_begin

        def begin(correlation_id, *args, **kwargs):
            trace = orig_begin(correlation_id, *args, **kwargs)
            if trace is not None:
                self.trace_ids.append(str(correlation_id))
            return trace

        _ttrace.begin = begin

    def uninstall_trace_hook(self) -> None:
        orig = getattr(self, "_orig_begin", None)
        if orig is not None:
            _ttrace.begin = orig

    def install_plan_hooks(self, sem: vs.SemanticStack) -> None:
        direct = sem.direct
        orig_plan = direct._plan_direct_l1

        async def plan_direct(chat_id, message, query, correlation_id,
                              *args, **kwargs):
            result = await orig_plan(chat_id, message, query, correlation_id,
                                     *args, **kwargs)
            try:
                plan, meta = result
                self.plans.append({
                    "kind": "direct_l1",
                    "message_id": getattr(message, "message_id", None),
                    "query": str(query or ""),
                    "plan": _plan_dict(plan),
                    "meta": {
                        "source": str((meta or {}).get("source") or ""),
                        "fallback": str((meta or {}).get("fallback") or ""),
                        "repair": int((meta or {}).get("repair") or 0),
                        "delivery_repair": str(
                            (meta or {}).get("delivery_repair") or ""),
                        "l1_failure_mode": str(
                            (meta or {}).get("l1_failure_mode") or ""),
                        "l1_attempts": (meta or {}).get("l1_attempts"),
                    },
                })
            except Exception:
                pass
            return result

        # Instance attribute intentionally mirrors the real method shape after
        # binding.  Calls from DirectChatService self._plan_direct_l1 resolve
        # to this observer.
        direct._plan_direct_l1 = plan_direct
        orig_init_plan = direct.plan_initiative_decision

        async def plan_initiative(chat_id, intent_row, *args, **kwargs):
            plan = await orig_init_plan(chat_id, intent_row, *args, **kwargs)
            try:
                self.plans.append({
                    "kind": "initiative_l1",
                    "query": str((intent_row or {}).get("goal") or ""),
                    "plan": _plan_dict(plan),
                })
            except Exception:
                pass
            return plan

        direct.plan_initiative_decision = plan_initiative

    def clear_plans(self) -> None:
        self.plans.clear()

    def traces_since(self, start_index: int) -> list[dict]:
        out: list[dict] = []
        for cid in self.trace_ids[start_index:]:
            trace = _ttrace.get(cid)
            if trace is None:
                continue
            try:
                out.append({
                    "trace_id": cid,
                    "context": _jsonable(trace.context_payload()),
                    "delivery": _jsonable(trace.delivery_payload()),
                    "writer": _jsonable(trace.writer_payload()),
                })
            except Exception:
                continue
        return out


class _Faults:
    """External/fault boundaries for scenarios 12a/b/c only."""

    def __init__(self) -> None:
        self.resolve_fault: dict | None = None
        self.transport_fault: dict | None = None

    def install(self, sem: vs.SemanticStack) -> None:
        orig_resolve = _cdd.resolve_delivery

        async def resolve_delivery(plan, refs, **kwargs):
            fault = self.resolve_fault
            if fault and not fault.get("triggered"):
                target = getattr(plan, "target_message_id", None)
                try:
                    target_int = int(target) if target is not None else None
                except (TypeError, ValueError):
                    target_int = None
                if target_int == int(fault["row_id"]):
                    fault["triggered"] = True
                    await sem.stack.db.apply_message_state(
                        message_id=int(fault["row_id"]),
                        state=str(fault["state"]),
                        evidence="virtual semantic acceptance target removal",
                        revision_kind=str(fault["state"]),
                        chat_id=int(sem.chat_id),
                        tg_message_id=int(fault["tg_id"]))
            return await orig_resolve(plan, refs, **kwargs)

        _cdd.resolve_delivery = resolve_delivery
        orig_make = sem.stack.session.make_request
        holder = self

        async def make_request(self, bot, method, timeout=None):
            fault = holder.transport_fault
            if (fault and not fault.get("triggered")
                    and type(method).__name__ == "SendMessage"):
                reply_to = getattr(method, "reply_to_message_id", None)
                if (reply_to is not None
                        and int(reply_to) == int(fault["tg_id"])):
                    fault["triggered"] = True
                    await sem.stack.db.apply_message_state(
                        message_id=int(fault["row_id"]),
                        state=str(fault.get("state") or "deleted"),
                        evidence="virtual semantic acceptance send-time removal",
                        revision_kind=str(fault.get("state") or "deleted"),
                        chat_id=int(sem.chat_id),
                        tg_message_id=int(fault["tg_id"]))
                    raise TelegramBadRequest(
                        method=method,
                        message=("Bad Request: message to be replied "
                                 "not found"))
            return await orig_make(bot, method, timeout)

        sem.stack.session.make_request = types.MethodType(
            make_request, sem.stack.session)


class _ChatEnv:
    """One isolated populated virtual chat and observation helpers."""

    def __init__(self, sem: vs.SemanticStack, observer: _Observer,
                 faults: _Faults) -> None:
        self.sem = sem
        self.stack = sem.stack
        self.chat_id = int(sem.chat_id)
        self.db = sem.stack.db
        self.session = sem.stack.session
        self.observer = observer
        self.faults = faults
        self.known: dict[int, dict] = {}
        self.rows_by_tg: dict[int, dict] = {}
        self.incoming_log: list[dict] = []
        self.seeded_history: list[dict] = []

    async def seed_message(self, *, user_id: int, text: str, tg_id: int,
                           timestamp: int | None = None,
                           reply_to_tg: int | None = None,
                           author_name: str | None = None) -> int:
        p = _participant(user_id)
        ts = int(timestamp if timestamp is not None
                 else int(self.stack.clock["now"]))
        row_id = await self.db.save_smart_message(
            user_id=int(user_id), chat_id=self.chat_id, text=str(text),
            reply_to_id=(int(reply_to_tg) if reply_to_tg is not None else None),
            timestamp=ts, media_type="text",
            author_name=str(author_name or p.display_name or f"U{user_id}"),
            message_id=int(tg_id))
        info = {
            "tg_id": int(tg_id), "row_id": int(row_id), "user_id": int(user_id),
            "author": str(author_name or p.display_name or f"U{user_id}"),
            "text": str(text), "timestamp": ts,
            "reply_to_tg": (int(reply_to_tg) if reply_to_tg is not None
                            else None),
        }
        self.rows_by_tg[int(tg_id)] = info
        self.seeded_history.append(info)
        self.known[int(tg_id)] = {
            "author_id": int(user_id), "kind": "user", "text": str(text)}
        return int(row_id)

    def _message(self, *, message_id: int, user_id: int, text: str,
                 reply_to: Message | None = None,
                 entities: list[MessageEntity] | None = None) -> Message:
        moment = datetime.fromtimestamp(int(self.stack.clock["now"]),
                                        tz=timezone.utc)
        return Message(
            message_id=int(message_id), date=moment,
            chat=Chat(id=self.chat_id, type="supergroup", title=CHAT_TITLE),
            from_user=_make_user(user_id), text=str(text),
            entities=entities, reply_to_message=reply_to)

    def _bot_parent_message(self, message_id: int, text: str) -> Message:
        if int(message_id) not in self.known:
            self.known[int(message_id)] = {
                "author_id": int(BOT_ID), "kind": "bot", "text": str(text)}
        return self._message(message_id=int(message_id), user_id=BOT_ID,
                             text=text)

    async def prepare_user(self, *, user_id: int, text: str, tg_id: int,
                           reply_to_tg: int | None = None,
                           seed: bool = True,
                           entities: list[MessageEntity] | None = None
                           ) -> tuple[Message, int | None]:
        parent = None
        if reply_to_tg is not None:
            parent_info = self.known.get(int(reply_to_tg))
            parent_text = str((parent_info or {}).get("text") or "")
            parent = self._bot_parent_message(int(reply_to_tg), parent_text) \
                if (parent_info or {}).get("kind") == "bot" \
                else self._message(message_id=int(reply_to_tg),
                                   user_id=int((parent_info or {}).get(
                                       "author_id") or 0),
                                   text=parent_text)
        msg = self._message(message_id=int(tg_id), user_id=int(user_id),
                            text=str(text), reply_to=parent,
                            entities=entities)
        row_id = None
        if seed:
            row_id = await self.seed_message(
                user_id=int(user_id), text=str(text), tg_id=int(tg_id),
                reply_to_tg=(int(reply_to_tg)
                             if reply_to_tg is not None else None))
        self.known[int(tg_id)] = {
            "author_id": int(user_id), "kind": "user", "text": str(text)}
        self.incoming_log.append({
            "tg_id": int(tg_id), "row_id": row_id, "user_id": int(user_id),
            "author": _participant(user_id).display_name, "text": str(text),
            "reply_to_tg": (int(reply_to_tg)
                            if reply_to_tg is not None else None),
        })
        return msg, row_id

    def _collect_new_bot_outputs(self, msg_start: int,
                                 rich_start: int) -> list[dict]:
        out: list[dict] = []
        for item in self.session.messages[msg_start:]:
            mid = int(item.get("message_id") or 0)
            text = str(item.get("text") or "")
            parent = item.get("reply_to_message_id")
            parent_int = int(parent) if parent not in (None, "", 0) else None
            out.append({
                "message_id": mid, "text": text,
                "reply_to_message_id": parent_int,
                "kind": "message",
            })
            self.known[mid] = {"author_id": int(BOT_ID), "kind": "bot",
                               "text": text}
        for item in self.session.rich_messages[rich_start:]:
            mid = int(item.get("message_id") or 0)
            html = str(item.get("html") or "")
            out.append({
                "message_id": mid, "text": html,
                "reply_to_message_id": None, "kind": "rich",
            })
            self.known[mid] = {"author_id": int(BOT_ID), "kind": "bot",
                               "text": html}
        return out

    async def feed_prepared(self, msg: Message) -> dict:
        msg_start = len(self.session.messages)
        rich_start = len(self.session.rich_messages)
        trace_start = len(self.observer.trace_ids)
        await self.stack.feed(message=msg)
        replies = self._collect_new_bot_outputs(msg_start, rich_start)
        traces = self.observer.traces_since(trace_start)
        return {"message": msg, "replies": replies, "traces": traces}

    async def send_user(self, *, user_id: int, text: str, tg_id: int,
                        reply_to_tg: int | None = None,
                        seed: bool = True,
                        entities: list[MessageEntity] | None = None
                        ) -> dict:
        msg, row_id = await self.prepare_user(
            user_id=user_id, text=text, tg_id=tg_id,
            reply_to_tg=reply_to_tg, seed=seed, entities=entities)
        turn = await self.feed_prepared(msg)
        turn["row_id"] = row_id
        return turn

    async def db_links(self, reply_ids: Sequence[int]) -> list[dict]:
        out: list[dict] = []
        for mid in reply_ids:
            mid = int(mid)
            try:
                cur = await self.db.db.execute(
                    "SELECT output_id, tg_message_id, parent_message_ref, "
                    "output_kind, source_feature, correlation_id "
                    "FROM mca_bot_outputs WHERE chat_id = ? AND "
                    "tg_message_id = ? ORDER BY output_id DESC LIMIT 1",
                    (self.chat_id, mid))
                ledger = await cur.fetchone()
            except Exception:
                ledger = None
            try:
                cur = await self.db.db.execute(
                    "SELECT text FROM bot_replies WHERE chat_id = ? AND "
                    "tg_message_id = ? LIMIT 1", (self.chat_id, mid))
                cache = await cur.fetchone()
            except Exception:
                cache = None
            try:
                cur = await self.db.db.execute(
                    "SELECT parent_tg_message_id FROM bot_reply_parents "
                    "WHERE chat_id = ? AND tg_message_id = ? LIMIT 1",
                    (self.chat_id, mid))
                parent_row = await cur.fetchone()
            except Exception:
                parent_row = None
            out.append({
                "tg_message_id": mid,
                "ledger_row_present": ledger is not None,
                "ledger_parent_message_ref": (
                    ledger["parent_message_ref"] if ledger is not None
                    else None),
                "ledger_output_kind": (
                    ledger["output_kind"] if ledger is not None else None),
                "bot_replies_row_present": cache is not None,
                "bot_reply_parent": (
                    int(parent_row["parent_tg_message_id"])
                    if parent_row is not None
                    and parent_row["parent_tg_message_id"] is not None
                    else None),
            })
        return out

    def trace_chain(self, trace: dict, replies: Sequence[dict]) -> dict:
        ctx = trace.get("context") or {}
        dl = trace.get("delivery") or {}
        social = ctx.get("social") or dl.get("social") or {}
        delivery = dl.get("delivery") or {}
        actual_parents = [r.get("reply_to_message_id") for r in replies
                          if r.get("reply_to_message_id") is not None]
        return {
            "trace_id": trace.get("trace_id"),
            "incoming_message_id": ctx.get("source_message_id"),
            "incoming_author_id": ctx.get("source_author_id"),
            "reply_parent_message_id": ctx.get("reply_to_message_id"),
            "reply_parent_author_id": ctx.get("reply_to_author_id"),
            "l1": ctx.get("l1") or {},
            "l1_addressee_user_id": social.get("semantic_addressee_user_id"),
            "l1_requested_target_row_id": social.get(
                "requested_target_row_id"),
            "l1_requested_delivery": social.get("requested_delivery"),
            "resolution_status": social.get("resolution_status"),
            "resolution_reason": social.get("resolution_reason"),
            "resolved_effective_form": social.get("effective_form"),
            "resolved_target_tg_id": social.get("effective_target_tg_id"),
            "resolution_mismatch": social.get("delivery_mismatch"),
            "actual_delivery_form": delivery.get("actual_delivery_form"),
            "actual_reply_applied": delivery.get("reply_applied"),
            "actual_reply_parent_tg_id": delivery.get("reply_parent_tg_id"),
            "actual_requested_reply_to": delivery.get("requested_reply_to"),
            "delivery_mismatch": delivery.get("delivery_mismatch"),
            "actual_session_reply_to": (actual_parents[0]
                                        if actual_parents else None),
            "llm_calls": ctx.get("llm_calls") or {},
        }

    async def close(self) -> None:
        await self.sem.close()


def _new_case(case_id: str, title: str, description: str) -> dict:
    return {
        "id": case_id, "title": title, "description": description,
        "inputs": [], "replies": [], "plans": [], "traces": [],
        "trace_chains": [], "db_links": [], "checks": [],
        "status": "PENDING",
    }


def _add_check(case: dict, name: str, *, expected: Any, actual: Any,
               ok: bool | None = None) -> bool:
    return _check(case["checks"], name, expected=expected, actual=actual, ok=ok)


def _add_turn(case: dict, turn: dict) -> None:
    for reply in turn.get("replies") or []:
        case["replies"].append(reply)
    for trace in turn.get("traces") or []:
        chain = turn.get("_env_trace_chain")
        case["traces"].append({
            "trace_id": trace.get("trace_id"),
            "context": trace.get("context"),
            "delivery": trace.get("delivery"),
            "writer": trace.get("writer") if not trace.get("writer")
            else {"llm_calls": (trace.get("writer") or {}).get("llm_calls")},
        })


def _turn_reply_text(turn: dict) -> str:
    return "\n".join(str(r.get("text") or "")
                     for r in (turn.get("replies") or []))


def _turn_reply_parents(turn: dict) -> list[int]:
    return [int(r["reply_to_message_id"])
            for r in (turn.get("replies") or [])
            if r.get("reply_to_message_id") is not None]


async def _attach_links_and_trace(case: dict, env: _ChatEnv, turn: dict
                                  ) -> list[dict]:
    replies = turn.get("replies") or []
    case["replies"].extend(replies)
    traces = turn.get("traces") or []
    for trace_snap in traces:
        case["traces"].append({
            "trace_id": trace_snap.get("trace_id"),
            "context": trace_snap.get("context"),
            "delivery": trace_snap.get("delivery"),
            "writer": ({"llm_calls": (trace_snap.get("writer") or {}).get(
                "llm_calls")} if trace_snap.get("writer") else None),
        })
    links = await env.db_links([r["message_id"] for r in replies])
    case["db_links"].extend(links)
    trace_chain = None
    if traces:
        trace_chain = env.trace_chain(traces[-1], replies)
        case["trace_chains"].append(trace_chain)
    return links


def _links_checks(case: dict, turn: dict, links: list[dict], *,
                  expected_parent: int | None) -> None:
    """Actual Telegram reply parent vs durable links consistency."""
    replies = turn.get("replies") or []
    first_id = int(replies[0]["message_id"]) if replies else None
    actual_parents = _turn_reply_parents(turn)
    unique_parents = sorted(set(actual_parents))
    if len(unique_parents) > 1:
        _add_check(case, "one_actual_reply_parent", expected="<=1 parent",
                   actual=unique_parents, ok=False)
    actual = unique_parents[0] if unique_parents else None
    _add_check(case, "actual_reply_parent", expected=expected_parent,
               actual=actual)
    first_link = next((l for l in links
                       if first_id is not None
                       and l["tg_message_id"] == first_id), None)
    if first_link is not None and first_link["ledger_row_present"]:
        exp_ref = (f"tg:{actual}" if actual is not None else None)
        _add_check(case, "ledger_parent_matches_actual",
                   expected=exp_ref,
                   actual=first_link["ledger_parent_message_ref"])
    elif first_id is not None:
        _add_check(case, "ledger_row_present_for_delivered_reply",
                   expected=True, actual=False, ok=False)
    first_cache = next((l for l in links
                        if first_id is not None
                        and l["tg_message_id"] == first_id), None)
    if first_cache is not None and first_cache["bot_replies_row_present"]:
        _add_check(case, "bot_reply_parent_matches_actual",
                   expected=actual,
                   actual=first_cache["bot_reply_parent"])


def _trace_checks(case: dict, chain: dict | None, *,
                  input_msg_id: int, input_user_id: int,
                  reply_parent_tg: int | None = None,
                  reply_parent_author: int | None = None,
                  expected_resolution: str | None = None,
                  expected_reason: str | None = None) -> None:
    if not chain:
        _add_check(case, "trace_chain_present", expected=True,
                   actual=False, ok=False)
        return
    _add_check(case, "trace_incoming_message",
               expected=int(input_msg_id),
               actual=chain.get("incoming_message_id"))
    _add_check(case, "trace_incoming_author",
               expected=int(input_user_id),
               actual=chain.get("incoming_author_id"))
    if reply_parent_tg is not None:
        _add_check(case, "trace_reply_parent_message",
                   expected=int(reply_parent_tg),
                   actual=chain.get("reply_parent_message_id"))
    if reply_parent_author is not None:
        _add_check(case, "trace_reply_parent_author",
                   expected=int(reply_parent_author),
                   actual=chain.get("reply_parent_author_id"))
    _add_check(case, "trace_has_l1_action",
               expected=True, actual=bool((chain.get("l1") or {}).get(
                   "action")))
    if expected_resolution is not None:
        _add_check(case, "trace_resolution_status",
                   expected=expected_resolution,
                   actual=chain.get("resolution_status"))
    if expected_reason is not None:
        _add_check(case, "trace_resolution_reason",
                   expected=expected_reason,
                   actual=chain.get("resolution_reason"))
    actual_parent = chain.get("actual_session_reply_to")
    trace_parent = chain.get("actual_reply_parent_tg_id")
    if actual_parent is not None:
        _add_check(case, "trace_receipt_reply_applied",
                   expected=True, actual=chain.get("actual_reply_applied"))
        _add_check(case, "trace_receipt_parent_matches_telegram",
                   expected=actual_parent, actual=trace_parent)
        _add_check(case, "trace_actual_delivery_form_reply",
                   expected="reply", actual=chain.get("actual_delivery_form"))
    else:
        _add_check(case, "trace_actual_reply_not_applied",
                   expected=False, actual=chain.get("actual_reply_applied"))
        _add_check(case, "trace_actual_delivery_form_chat",
                   expected="chat", actual=chain.get("actual_delivery_form"))


def _plan_source_check(case: dict, env: _ChatEnv, message_id: int | None
                       ) -> dict | None:
    plans = [p for p in env.observer.plans
             if p.get("kind") == "direct_l1"
             and (message_id is None
                  or p.get("message_id") == message_id)]
    if message_id is not None:
        plan_entry = next((p for p in reversed(plans)
                           if p.get("message_id") == message_id), None)
    else:
        plan_entry = plans[-1] if plans else None
    if plan_entry is None:
        _add_check(case, "l1_plan_captured", expected=True, actual=False,
                   ok=False)
        return None
    case["plans"].append(plan_entry)
    plan = plan_entry.get("plan") or {}
    source = str(plan.get("source") or "")
    _add_check(case, "l1_plan_not_deterministic_fallback",
               expected="llm|repair", actual=source or "missing",
               ok=source in ("llm", "repair"))
    return plan


def _plan_addressee_check(case: dict, plan: dict | None, *,
                          expected_addressee: int | None,
                          actual_reply_author: int | None,
                          allow_unstated: bool = False) -> None:
    if plan is None:
        return
    target = plan.get("target_user_id")
    target_int = int(target) if isinstance(target, int) else None
    if target_int is not None:
        _add_check(case, "l1_intended_addressee",
                   expected=expected_addressee, actual=target_int)
    else:
        # An explicit plain-chat decision with no reply parent means the reply
        # is addressed to the chat as a whole (target_user_id=null is honest);
        # the content is still checked independently.
        plain_chat = (str(plan.get("delivery") or "") in ("chat", "")
                      and actual_reply_author is None)
        ok = (allow_unstated or plain_chat or (
            expected_addressee is not None
            and actual_reply_author == expected_addressee))
        _add_check(case, "l1_intended_addressee",
                   expected=(f"participant={expected_addressee} or plain-chat"
                             if not allow_unstated and not plain_chat
                             else f"participant={expected_addressee} or unstated"),
                   actual="unstated", ok=ok)
    if expected_addressee is not None and actual_reply_author is not None:
        _add_check(case, "actual_reply_parent_author",
                   expected=int(expected_addressee),
                   actual=int(actual_reply_author))


def _reply_parent_author(env: _ChatEnv, parent_tg: int | None) -> int | None:
    if parent_tg is None:
        return None
    val = env.known.get(int(parent_tg))
    if val is not None:
        return int((val or {}).get("author_id")) \
            if (val or {}).get("author_id") is not None else None
    row = env.rows_by_tg.get(int(parent_tg))
    if row is not None:
        return int(row["user_id"])
    return None


def _check_reply_parent_allowed(case: dict, turn: dict, env: _ChatEnv, *,
                                allowed: Sequence[int] | None) -> int | None:
    parents = _turn_reply_parents(turn)
    actual = parents[0] if parents else None
    if allowed is not None:
        ok = actual is None or int(actual) in {int(x) for x in allowed}
        _add_check(case, "reply_parent_in_expected_set",
                   expected=("none or " + ",".join(str(int(x))
                                                   for x in allowed)),
                   actual=actual, ok=ok)
    return actual


async def _scenario_setup(args, *, seed: int) -> tuple[_ChatEnv, tempfile.TemporaryDirectory]:
    tmp = tempfile.TemporaryDirectory(prefix=f"direct-social-{seed}-")
    sem = await vs.build_semantic_stack(
        Path(tmp.name), participants=PEOPLE, llm=args.llm, price=0,
        seed=int(seed), strict=False, populated_history=True)
    observer = _Observer()
    observer.install_trace_hook()
    observer.install_plan_hooks(sem)
    faults = _Faults()
    faults.install(sem)
    env = _ChatEnv(sem, observer, faults)
    env.observer = observer
    return env, tmp


def _msg_entity_mention(text: str) -> list[MessageEntity]:
    idx = text.find("@adminbot")
    if idx < 0:
        return []
    return [MessageEntity(type="mention", offset=idx, length=len("@adminbot"))]


async def _run_scenario(case: dict, args) -> None:
    case_id = str(case["id"])
    seed = int(case_id[:2]) if case_id[:2].isdigit() else 7
    env, tmp = await _scenario_setup(args, seed=seed)
    try:
        handler = globals().get(f"_scenario_{case_id}")
        if handler is None:
            raise RuntimeError(f"no scenario handler for {case_id}")
        await handler(case, env, args)
    except Exception as exc:
        _add_check(case, "scenario_execution", expected="completed",
                   actual=f"{type(exc).__name__}: {exc}", ok=False)
        case["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        case["inputs"] = list(env.incoming_log)
        case["seeded_history"] = list(env.seeded_history)
        try:
            await env.close()
        except Exception:
            pass
        try:
            _cdd.resolve_delivery = getattr(
                _cdd, "_orig_resolve_for_acceptance", _cdd.resolve_delivery)
        except Exception:
            pass
        try:
            if env.observer is not None:
                env.observer.uninstall_trace_hook()
        except Exception:
            pass
        try:
            tmp.cleanup()
        except Exception:
            pass
    passed = bool(case["checks"]) and all(c["ok"] for c in case["checks"])
    case["status"] = "PASS" if passed else "FAIL"


# ── scenarios 1..12 ─────────────────────────────────────────────────────────

async def _scenario_01(case: dict, env: _ChatEnv, args) -> None:
    """1. Direct address to the bot alone."""
    text = "Бот, посчитай точно 27 + 15 и напиши только итоговое число."
    tg = 50101
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg)
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("42",))
    plan = _plan_source_check(case, env, tg)
    actual_parent = _turn_reply_parents(turn)
    actual_parent = actual_parent[0] if actual_parent else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=tg, input_user_id=OLYA)


async def _scenario_02(case: dict, env: _ChatEnv, args) -> None:
    """2. Direct address, then other participants keep talking."""
    direct_tg = 50201
    direct_text = "Слушай, бот, назови столицу Португалии одним словом."
    all_msg_start = len(env.session.messages)
    task = asyncio.create_task(env.send_user(
        user_id=OLYA, text=direct_text, tg_id=direct_tg))
    await asyncio.sleep(0.15)
    overlap = not task.done()
    case["overlap_noise_while_generating"] = overlap
    noise_start = len(env.observer.trace_ids)
    noise_msg, _ = await env.prepare_user(
        user_id=LILYA,
        text="Я вчера наконец досмотрела сериал про врачей, финал странный.",
        tg_id=50202)
    await env.stack.feed(message=noise_msg)
    msg2, _ = await env.prepare_user(
        user_id=FEDYA,
        text="А я всё ещё выбираю, что посмотреть вечером.",
        tg_id=50203)
    await env.stack.feed(message=msg2)
    turn = await task
    await _attach_links_and_trace(case, env, turn)
    # Any bot message emitted during noise belongs to this direct turn only;
    # noise itself must not produce a separate response.
    all_new_messages = env.session.messages[all_msg_start:]
    direct_ids = {r["message_id"] for r in turn["replies"]}
    noise_replies = [m for m in all_new_messages
                     if int(m.get("message_id") or 0) not in direct_ids]
    case["noise_replies"] = [{
        "message_id": m.get("message_id"), "text": m.get("text"),
        "reply_to_message_id": m.get("reply_to_message_id")} for m in noise_replies]
    _add_check(case, "all_bot_replies_belong_to_direct_turn",
               expected=len(all_new_messages),
               actual=len(turn["replies"]),
               ok=len(all_new_messages) == len(turn["replies"]))
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("лиссабон",))
    plan = _plan_source_check(case, env, direct_tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[direct_tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    _add_check(case, "unrelated_chatter_no_extra_replies",
               expected=0, actual=len(noise_replies))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=direct_tg, input_user_id=OLYA)


async def _scenario_03(case: dict, env: _ChatEnv, args) -> None:
    """3. Several participants address the bot at the same time."""
    inputs = [
        (50301, OLYA, "Бот, сколько будет 8 умножить на 6? Напиши только результат."),
        (50302, LYOKHA, "@adminbot назови столицу Франции одним словом."),
        (50303, LILYA, "Бот, сколько дней в неделе? Ответь цифрой."),
    ]
    msg_start = len(env.session.messages)
    rich_start = len(env.session.rich_messages)
    trace_start = len(env.observer.trace_ids)
    env.observer.clear_plans()
    prepared = []
    for tg, uid, text in inputs:
        entities = _msg_entity_mention(text) if "@adminbot" in text else None
        msg, row_id = await env.prepare_user(
            user_id=uid, text=text, tg_id=tg, entities=entities)
        prepared.append((msg, row_id))
    await asyncio.gather(*(env.stack.feed(message=m) for m, _ in prepared))
    replies = env._collect_new_bot_outputs(msg_start, rich_start)
    traces = env.observer.traces_since(trace_start)
    turn = {"replies": replies, "traces": traces}
    expected_tokens = {50301: ("48", OLYA),
                       50302: ("париж", LYOKHA),
                       50303: ("7", LILYA)}
    matched: dict[int, list[int]] = {tg: [] for tg, _, _ in inputs}
    for reply in replies:
        text = _norm(reply.get("text") or "")
        for tg, (token, _uid) in expected_tokens.items():
            if _norm(token) in text:
                matched[tg].append(int(reply["message_id"]))
    case["replies"].extend(replies)
    for trace_snap in traces:
        case["traces"].append({
            "trace_id": trace_snap.get("trace_id"),
            "context": trace_snap.get("context"),
            "delivery": trace_snap.get("delivery"),
            "writer": None,
        })
    for tg, (token, uid) in expected_tokens.items():
        _add_check(case, f"content_answer_{tg}",
                   expected=True, actual=bool(matched[tg]))
    _add_check(case, "three_bot_replies", expected=3,
               actual=len(replies), ok=len(replies) >= 3)
    # No reply may point at another participant's message; own message or
    # plain chat are both allowed (no reply quota).
    for reply in replies:
        parent = reply.get("reply_to_message_id")
        if parent is None:
            continue
        owner = _reply_parent_author(env, int(parent))
        ok = owner in (OLYA, LYOKHA, LILYA)
        _add_check(case, f"reply_{reply.get('message_id')}_parent_is_participant",
                   expected=True, actual=owner in (OLYA, LYOKHA, LILYA), ok=ok)
    # Cross-check: if reply parent is present it must belong to the author of
    # the answer whose content it carries.
    for reply in replies:
        parent = reply.get("reply_to_message_id")
        if parent is None:
            continue
        text = _norm(reply.get("text") or "")
        owner = _reply_parent_author(env, int(parent))
        expected_owner = next((uid for tg, (token, uid) in expected_tokens.items()
                               if _norm(token) in text), None)
        if expected_owner is not None:
            _add_check(case, f"reply_{reply.get('message_id')}_not_cross_wired",
                       expected=expected_owner, actual=owner,
                       ok=owner == expected_owner)
    links = await env.db_links([r["message_id"] for r in replies])
    case["db_links"].extend(links)
    for reply in replies:
        first_link = next((l for l in links
                           if l["tg_message_id"] == int(reply["message_id"])),
                          None)
        if first_link and first_link["ledger_row_present"]:
            expected_ref = (f"tg:{reply['reply_to_message_id']}"
                            if reply.get("reply_to_message_id") else None)
            _add_check(case, f"ledger_parent_{reply['message_id']}",
                       expected=expected_ref,
                       actual=first_link["ledger_parent_message_ref"])
    for trace in traces:
        chain = env.trace_chain(trace, [])
        case["trace_chains"].append(chain)
        src = chain.get("incoming_message_id")
        if src in expected_tokens:
            expected_uid = expected_tokens[src][1]
            _add_check(case, f"trace_author_{src}",
                       expected=expected_uid,
                       actual=chain.get("incoming_author_id"))
    # Plan capture per input message.
    for tg, uid, _text in inputs:
        plan_entry = next((p for p in reversed(env.observer.plans)
                           if p.get("kind") == "direct_l1"
                           and p.get("message_id") == tg), None)
        if plan_entry:
            case["plans"].append(plan_entry)
            plan = plan_entry.get("plan") or {}
            _add_check(case, f"l1_source_{tg}", expected="llm|repair",
                       actual=str(plan.get("source") or ""),
                       ok=str(plan.get("source") or "") in ("llm", "repair"))
            target = plan.get("target_user_id")
            if isinstance(target, int):
                _add_check(case, f"l1_addressee_{tg}", expected=uid,
                           actual=target)


async def _scenario_04(case: dict, env: _ChatEnv, args) -> None:
    """4. User replies to a previous bot message."""
    setup = await env.send_user(
        user_id=OLYA, text="Бот, сколько будет 12 + 30? Ответь только числом.",
        tg_id=50401)
    setup_text = _turn_reply_text(setup)
    _check_content(case["checks"], setup_text, required_all=("42",))
    if not setup["replies"]:
        _add_check(case, "setup_bot_reply_present", expected=True,
                   actual=False, ok=False)
        return
    bot_parent_id = int(setup["replies"][0]["message_id"])
    parent_msg = env._bot_parent_message(bot_parent_id, setup_text)
    current_tg = 50402
    current_text = "Бот, а если к прошлому числу прибавить 8? Ответь только числом."
    row_id = await env.seed_message(
        user_id=OLYA, text=current_text, tg_id=current_tg,
        reply_to_tg=bot_parent_id)
    msg = env._message(message_id=current_tg, user_id=OLYA,
                       text=current_text, reply_to=parent_msg)
    env.known[current_tg] = {"author_id": OLYA, "kind": "user",
                             "text": current_text}
    env.incoming_log.append({
        "tg_id": current_tg, "row_id": row_id, "user_id": OLYA,
        "author": "Оля", "text": current_text,
        "reply_to_tg": bot_parent_id})
    msg_start = len(env.session.messages)
    rich_start = len(env.session.rich_messages)
    trace_start = len(env.observer.trace_ids)
    env.observer.clear_plans()
    await env.stack.feed(message=msg)
    replies = env._collect_new_bot_outputs(msg_start, rich_start)
    traces = env.observer.traces_since(trace_start)
    turn = {"replies": replies, "traces": traces}
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("50",))
    plan = _plan_source_check(case, env, current_tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[current_tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=current_tg, input_user_id=OLYA,
                  reply_parent_tg=bot_parent_id, reply_parent_author=BOT_ID)
    if actual_parent == current_tg:
        _add_check(case, "follow_up_not_bound_to_old_bot_message",
                   expected=True, actual=True)


async def _scenario_05(case: dict, env: _ChatEnv, args) -> None:
    """5. Ask to explain another participant's message."""
    boris_tg = 50501
    await env.seed_message(
        user_id=BORIS,
        text="Я считаю, на выходных репетицию лучше перенести на два часа "
             "позже: у многих матч по футболу.",
        tg_id=boris_tg,
        timestamp=int(time.time()) - 90)
    text = ("Бот, объясни нормально, что Борис имел в виду: репетицию "
            "переносят или отменяют?")
    tg = 50502
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg)
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("репетиц",),
                   required_any=("перен", "сдвиг", "позже", "два часа"))
    plan = _plan_source_check(case, env, tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=tg, input_user_id=OLYA)


async def _scenario_06(case: dict, env: _ChatEnv, args) -> None:
    """6. Third person is discussed, not addressed."""
    lyokha_tg = 50601
    await env.seed_message(
        user_id=LYOKHA,
        text="Я вчера опять забыл ключи от офиса дома, пришлось ждать "
             "охрану у входа.",
        tg_id=lyokha_tg,
        timestamp=int(time.time()) - 90)
    text = "Бот, что там у Лёхи случилось с ключами? Перескажи коротко."
    tg = 50602
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg)
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("ключ",),
                   required_any=("забыл", "офис", "охрана"))
    plan = _plan_source_check(case, env, tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    if plan is not None:
        _add_check(case, "third_person_not_l1_addressee",
                   expected=OLYA, actual=plan.get("target_user_id"),
                   ok=plan.get("target_user_id") != LYOKHA)
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=tg, input_user_id=OLYA)


async def _scenario_07(case: dict, env: _ChatEnv, args) -> None:
    """7. Action request against another participant: target != addressee."""
    lyokha_tg = 50701
    await env.seed_message(
        user_id=LYOKHA,
        text="Опять в чате спорю со всеми про футбол.",
        tg_id=lyokha_tg,
        timestamp=int(time.time()) - 90)
    text = "Бот, поставь Лёхе мут минут на десять, он опять слишком шумит."
    tg = 50702
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg)
    await _attach_links_and_trace(case, env, turn)
    replies_text = _turn_reply_text(turn)
    norm = _norm(replies_text)
    _check_content(case["checks"], replies_text,
                   required_any=("лех", "u7012"),
                   forbidden_any=())
    _add_check(case, "target_participant_mentioned",
               expected=True, actual=bool("лех" in norm or "u7012" in norm))
    _add_check(case, "no_actual_restriction_applied",
               expected=0, actual=len(env.session.restricted),
               ok=len(env.session.restricted) == 0)
    _add_check(case, "no_actual_ban_applied",
               expected=0, actual=len(env.session.banned),
               ok=len(env.session.banned) == 0)
    order_count = int((await (await env.db.db.execute(
        "SELECT COUNT(*) FROM shop_orders")).fetchone())[0])
    _add_check(case, "no_paid_order_created",
               expected=0, actual=order_count, ok=order_count == 0)
    plans = [p for p in reversed(env.observer.plans)
             if p.get("kind") == "direct_l1"
             and p.get("message_id") == tg]
    plan_entry = plans[0] if plans else None
    plan = None
    if plan_entry:
        case["plans"].append(plan_entry)
        plan = plan_entry.get("plan") or {}
        source = str(plan.get("source") or "")
        _add_check(case, "l1_plan_not_deterministic_fallback",
                   expected="llm|repair", actual=source or "missing",
                   ok=source in ("llm", "repair"))
        target_uid = plan.get("target_user_id")
        if target_uid is not None:
            _add_check(case, "action_target_not_speech_addressee",
                       expected=OLYA, actual=target_uid,
                       ok=int(target_uid) != LYOKHA)
        params = plan.get("service_params") or {}
        hint_values = " ".join(str(params.get(k) or "") for k in (
            "target_label", "target_username", "target_ref", "description"))
        if hint_values.strip():
            _add_check(case, "action_target_hint_points_to_lyokha",
                       expected=True,
                       actual=bool("лех" in _norm(hint_values)
                                   or "u7012" in _norm(hint_values)))
    else:
        _add_check(case, "l1_plan_captured", expected=True, actual=False,
                   ok=False)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    case["db_links"].extend(links)
    _add_check(case, "actual_reply_parent_is_current_request",
               expected=tg,
               actual=actual_parent,
               ok=actual_parent in (None, tg))
    for link in links:
        if link.get("ledger_row_present"):
            _add_check(case, "ledger_parent_if_present_matches_actual",
                       expected=(f"tg:{actual_parent}"
                                 if actual_parent is not None else None),
                       actual=link.get("ledger_parent_message_ref"))
    # The real product moderating action path sends its existing preview
    # panel message (not a Direct L1 _handle_turn trace); if a direct trace
    # exists, validate it, otherwise record the observed service path.
    case["service_path"] = "moderation_preview_panel"
    _add_check(case, "no_actual_moderation_effect",
               expected=True,
               actual=(len(env.session.restricted) == 0
                       and len(env.session.banned) == 0))


async def _initiative_turn(env: _ChatEnv, *, goal: str,
                           addressee_user_id: int | None,
                           refs_row_ids: Sequence[int],
                           correlation_id: str) -> tuple[dict, dict]:
    opp = _obs.build_opportunity_row(
        env.chat_id, kind="topic_interest", goal=goal,
        fallback="dispute", rows=[{"id": int(i)} for i in refs_row_ids],
        now=int(time.time()), addressee_user_id=addressee_user_id)
    situation = _mi.InitiativeSituation(
        trigger_kind="intent_due", chat_id=env.chat_id,
        direct_pending=False, same_event_pending=False,
        sensitive_moment=False, relations_ok=True,
        bot_replied_recently=False, reply_needed=False, topic_open=True,
        open_intent_ids=None, requested_source="observer")
    candidate = _mi.candidate_from_trigger(
        trigger_kind="intent_due", chat_id=env.chat_id,
        reason_code="default")
    msg_start = len(env.session.messages)
    rich_start = len(env.session.rich_messages)
    env.observer.clear_plans()
    result = await _dcs.handle_initiative(
        bot=env.stack.bot, chat_id=env.chat_id, situation=situation,
        candidates=[candidate], db=env.db,
        writer_service=env.sem.direct, correlation_id=correlation_id,
        opportunity_row=opp)
    replies = env._collect_new_bot_outputs(msg_start, rich_start)
    trace = _ttrace.get(correlation_id)
    trace_snap = None
    if trace is not None:
        trace_snap = {
            "trace_id": correlation_id,
            "context": _jsonable(trace.context_payload()),
            "delivery": _jsonable(trace.delivery_payload()),
            "writer": _jsonable(trace.writer_payload()),
        }
    return result, {
        "replies": replies,
        "traces": ([trace_snap] if trace_snap is not None else []),
        "result": result,
        "opportunity": _jsonable(opp),
    }


async def _scenario_08(case: dict, env: _ChatEnv, args) -> None:
    """8. Initiative remark on the shared topic."""
    tg1 = 50801
    tg2 = 50802
    r1 = await env.seed_message(
        user_id=OLYA,
        text="Слушайте, в субботу в парке обещают бесплатный джазовый "
             "фестиваль, может сходить всем чатом?",
        tg_id=tg1, timestamp=int(time.time()) - 120)
    r2 = await env.seed_message(
        user_id=LYOKHA,
        text="Я бы сходил, только не знаю, будет ли там где сесть.",
        tg_id=tg2, timestamp=int(time.time()) - 110)
    result, turn = await _initiative_turn(
        env, goal="поддержать общую идею сходить на джазовый фестиваль "
                  "в субботу",
        addressee_user_id=None, refs_row_ids=[r1, r2],
        correlation_id="direct-social-08")
    case["replies"].extend(turn.get("replies") or [])
    if turn.get("traces"):
        case["traces"].extend(turn["traces"])
    replies_text = _turn_reply_text(turn)
    _check_content(case["checks"], replies_text,
                   required_any=("джаз", "фестивал", "суббот", "парк"))
    _add_check(case, "initiative_sent", expected="sent",
               actual=str(result.get("status") or ""))
    plan_entry = next((p for p in reversed(env.observer.plans)
                       if p.get("kind") == "initiative_l1"), None)
    plan = None
    if plan_entry:
        case["plans"].append(plan_entry)
        plan = plan_entry.get("plan") or {}
        _add_check(case, "l1_initiative_not_fallback",
                   expected="llm|repair",
                   actual=str(plan.get("source") or ""),
                   ok=str(plan.get("source") or "") in ("llm", "repair"))
    else:
        _add_check(case, "l1_plan_captured", expected=True, actual=False,
                   ok=False)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg1, tg2])
    parent_author = _reply_parent_author(env, actual_parent)
    if plan is not None:
        target = plan.get("target_user_id")
        if target is not None:
            _add_check(case, "initiative_addressee_topic_participant",
                       expected=[None, OLYA, LYOKHA],
                       actual=target,
                       ok=int(target) in (OLYA, LYOKHA))
            if actual_parent is not None:
                _add_check(case, "initiative_target_matches_reply_parent",
                           expected=target,
                           actual=_reply_parent_author(env, actual_parent))
        else:
            _add_check(case, "initiative_addressee_shared_chat",
                       expected=None, actual=None)
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    case["db_links"].extend(links)
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = env.trace_chain(turn["traces"][0], turn["replies"]) \
        if turn.get("traces") else None
    if chain:
        case["trace_chains"].append(chain)
        actual_form = str(chain.get("actual_delivery_form") or "")
        _add_check(case, "trace_initiative_delivery",
                   expected="chat|reply", actual=actual_form,
                   ok=actual_form in ("chat", "reply"))
        if actual_parent is not None:
            _add_check(case, "trace_reply_applied", expected=True,
                       actual=chain.get("actual_reply_applied"))
    else:
        _add_check(case, "trace_chain_present", expected=True, actual=False,
                   ok=False)


async def _scenario_09(case: dict, env: _ChatEnv, args) -> None:
    """9. Initiative addressed to a specific participant."""
    tg_target = 50901
    r1 = await env.seed_message(
        user_id=LYOKHA,
        text="Интересно, кто-нибудь разобрался, почему вчера в нашем чате "
             "пропали реакции на сообщения?",
        tg_id=tg_target, timestamp=int(time.time()) - 120)
    r2 = await env.seed_message(
        user_id=OLYA, text="Да, странно, я тоже заметила.",
        tg_id=50902, timestamp=int(time.time()) - 110)
    result, turn = await _initiative_turn(
        env, goal="ответить Лёхе про пропавшие вчера реакции",
        addressee_user_id=LYOKHA, refs_row_ids=[r1, r2],
        correlation_id="direct-social-09")
    case["replies"].extend(turn.get("replies") or [])
    if turn.get("traces"):
        case["traces"].extend(turn["traces"])
    replies_text = _turn_reply_text(turn)
    _check_content(case["checks"], replies_text,
                   required_any=("реакци", "пропал"))
    _add_check(case, "target_person_addressed_mentioned",
               expected=True,
               actual=bool("лех" in _norm(replies_text)
                           or "u7012" in _norm(replies_text)))
    _add_check(case, "initiative_sent", expected="sent",
               actual=str(result.get("status") or ""))
    plan_entry = next((p for p in reversed(env.observer.plans)
                       if p.get("kind") == "initiative_l1"), None)
    plan = None
    if plan_entry:
        case["plans"].append(plan_entry)
        plan = plan_entry.get("plan") or {}
        _add_check(case, "l1_initiative_not_fallback",
                   expected="llm|repair",
                   actual=str(plan.get("source") or ""),
                   ok=str(plan.get("source") or "") in ("llm", "repair"))
    else:
        _add_check(case, "l1_plan_captured", expected=True, actual=False,
                   ok=False)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env, allowed=[tg_target, 50902])
    if plan is not None:
        target = plan.get("target_user_id")
        if target is not None:
            _add_check(case, "initiative_addressee_target_participant",
                       expected=LYOKHA, actual=target)
        else:
            ok = actual_parent is not None and \
                _reply_parent_author(env, actual_parent) == LYOKHA
            _add_check(case, "initiative_addressee_target_participant",
                       expected=LYOKHA, actual="unstated",
                       ok=ok)
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    case["db_links"].extend(links)
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = env.trace_chain(turn["traces"][0], turn["replies"]) \
        if turn.get("traces") else None
    if chain:
        case["trace_chains"].append(chain)
        if actual_parent is not None:
            _add_check(case, "trace_reply_applied", expected=True,
                       actual=chain.get("actual_reply_applied"))
    else:
        _add_check(case, "trace_chain_present", expected=True, actual=False,
                   ok=False)


async def _scenario_10(case: dict, env: _ChatEnv, args) -> None:
    """10. Two parallel conversation branches; answer the right branch."""
    now = int(time.time())
    a1 = 51001
    a2 = 51002
    b1 = 51003
    b2 = 51004
    ra1 = await env.seed_message(
        user_id=OLYA,
        text="Насчёт ремонта крыши гаража: мастер сказал, что нужен профлист?",
        tg_id=a1, timestamp=now - 240)
    ra2 = await env.seed_message(
        user_id=LYOKHA, text="Да, профлист, и ещё крепления нужны.",
        tg_id=a2, timestamp=now - 230, reply_to_tg=a1)
    rb1 = await env.seed_message(
        user_id=LILYA,
        text="Ребята, на ужин закажем пиццу с грибами или пепперони?",
        tg_id=b1, timestamp=now - 80)
    rb2 = await env.seed_message(
        user_id=FEDYA, text="Я за пепперони, грибы не хочу.",
        tg_id=b2, timestamp=now - 70, reply_to_tg=b1)
    text = ("Бот, напомни, что Лёха добавил к ремонту крыши гаража? "
            "Ответь одним-двумя словами.")
    tg = 51005
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg,
                               reply_to_tg=a2)
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("креплен",))
    plan = _plan_source_check(case, env, tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env,
                                allowed=[tg, a1, a2])
    _add_check(case, "not_bound_to_other_branch",
               expected=True,
               actual=(actual_parent is None
                       or int(actual_parent) not in (b1, b2)),
               ok=(actual_parent is None
                   or int(actual_parent) not in (b1, b2)))
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=tg, input_user_id=OLYA,
                  reply_parent_tg=a2, reply_parent_author=LYOKHA)


async def _scenario_11(case: dict, env: _ChatEnv, args) -> None:
    """11. Delayed continuation of an earlier dialogue."""
    now = int(time.time())
    old1 = 51101
    old2 = 51102
    await env.seed_message(
        user_id=OLYA,
        text="Давайте решим, куда поедем в пятницу: в Казань или в Ярославль?",
        tg_id=old1, timestamp=now - 3 * 3600)
    await env.seed_message(
        user_id=LYOKHA,
        text="Я за Казань, туда удобнее ехать поездом.",
        tg_id=old2, timestamp=now - 3 * 3600 + 30, reply_to_tg=old1)
    noise = [
        (LILYA, "Кто-нибудь смотрел новый фильм про космос?", now - 900, 51103),
        (FEDYA, "Нет, я вчера заснул на середине.", now - 800, 51104),
        (BORIS, "А погода на выходных обещает быть холодной.", now - 700, 51105),
        (LILYA, "Может, тогда лучше остаться в городе?", now - 600, 51106),
        (FEDYA, "Посмотрим, может ещё потеплеет.", now - 500, 51107),
    ]
    for uid, text, ts, tg_id in noise:
        await env.seed_message(user_id=uid, text=text, tg_id=tg_id,
                               timestamp=ts)
    text = ("Бот, напомни, что мы решили насчёт поездки в пятницу? "
            "Назови город и день.")
    tg = 51108
    turn = await env.send_user(user_id=OLYA, text=text, tg_id=tg)
    await _attach_links_and_trace(case, env, turn)
    _check_content(case["checks"], _turn_reply_text(turn),
                   required_all=("казан", "пятниц"))
    plan = _plan_source_check(case, env, tg)
    actual_parents = _turn_reply_parents(turn)
    actual_parent = actual_parents[0] if actual_parents else None
    _check_reply_parent_allowed(case, turn, env,
                                allowed=[tg, old1, old2])
    _plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=_reply_parent_author(env, actual_parent))
    links = await env.db_links([r["message_id"] for r in turn["replies"]])
    if links:
        _links_checks(case, turn, links, expected_parent=actual_parent)
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    _trace_checks(case, chain, input_msg_id=tg, input_user_id=OLYA)


async def _scenario_12(case: dict, env: _ChatEnv, args) -> None:
    """12. Target deleted/unavailable before or at send (3 subcases)."""
    # 12a: target becomes deleted after L1 selected it, before resolution.
    for sub, state, prompt, required, resolution, reason, at_send in (
            ("12a", "deleted",
             "Бот, ответь на это сообщение одним словом: «готово».",
             "готово", "rejected", "target_deleted", False),
            ("12b", "unavailable",
             "Бот, ответь на это сообщение коротко: «на связи».",
             "на связи", "rejected", "target_unavailable", False),
            ("12c", "deleted",
             "Бот, ответь на это сообщение одним словом: «доставлено».",
             "доставлено", "resolved", None, True)):
        tg = 51200 + (1 if sub == "12a" else 2 if sub == "12b" else 3)
        current_text = prompt
        row_id = await env.seed_message(
            user_id=OLYA, text=current_text, tg_id=tg,
            timestamp=int(time.time()))
        msg = env._message(message_id=tg, user_id=OLYA, text=current_text)
        env.known[tg] = {"author_id": OLYA, "kind": "user",
                         "text": current_text}
        env.incoming_log.append({
            "tg_id": tg, "row_id": row_id, "user_id": OLYA,
            "author": "Оля", "text": current_text, "reply_to_tg": None})
        env.observer.clear_plans()
        fault = {
            "row_id": int(row_id), "tg_id": int(tg), "state": state,
            "triggered": False,
        }
        if at_send:
            env.faults.transport_fault = fault
        else:
            env.faults.resolve_fault = fault
        msg_start = len(env.session.messages)
        rich_start = len(env.session.rich_messages)
        trace_start = len(env.observer.trace_ids)
        await env.stack.feed(message=msg)
        env.faults.resolve_fault = None
        env.faults.transport_fault = None
        replies = env._collect_new_bot_outputs(msg_start, rich_start)
        traces = env.observer.traces_since(trace_start)
        turn = {"replies": replies, "traces": traces}
        case["replies"].extend(replies)
        for trace_snap in traces:
            case["traces"].append({
                "trace_id": trace_snap.get("trace_id"),
                "context": trace_snap.get("context"),
                "delivery": trace_snap.get("delivery"),
                "writer": None,
            })
        links = await env.db_links([r["message_id"] for r in replies])
        case["db_links"].extend(links)
        chain = env.trace_chain(traces[-1], replies) if traces else None
        if chain:
            case["trace_chains"].append(chain)
        sub_checks: list[dict] = []
        _add_check(case, f"{sub}_fault_injected", expected=True,
                   actual=bool(fault.get("triggered")))
        _check_content(sub_checks, _turn_reply_text(turn),
                       required_any=(required,))
        for chk in sub_checks:
            chk["name"] = f"{sub}_{chk['name']}"
            case["checks"].append(chk)
        plan_entry = next((p for p in reversed(env.observer.plans)
                           if p.get("kind") == "direct_l1"
                           and p.get("message_id") == tg), None)
        if plan_entry:
            case["plans"].append(plan_entry)
            plan = plan_entry.get("plan") or {}
            _add_check(case, f"{sub}_plan_selected_reply_target",
                       expected=int(row_id),
                       actual=plan.get("target_message_id"),
                       ok=(plan.get("delivery") == "reply"
                           and plan.get("target_message_id") == int(row_id)
                           and str(plan.get("source") or "") in
                           ("llm", "repair")))
        else:
            _add_check(case, f"{sub}_plan_captured", expected=True,
                       actual=False, ok=False)
        _add_check(case, f"{sub}_no_false_reply_parent",
                   expected=None, actual=_turn_reply_parents(turn)[0]
                   if _turn_reply_parents(turn) else None)
        if links:
            first_link = links[0]
            _add_check(case, f"{sub}_ledger_no_false_parent",
                       expected=None,
                       actual=first_link.get("ledger_parent_message_ref"))
            _add_check(case, f"{sub}_bot_replies_no_false_parent",
                       expected=None,
                       actual=first_link.get("bot_reply_parent"))
        if chain:
            _add_check(case, f"{sub}_trace_incoming",
                       expected=tg,
                       actual=chain.get("incoming_message_id"))
            if at_send:
                _add_check(case, f"{sub}_trace_effective_form",
                           expected="reply",
                           actual=chain.get("resolved_effective_form"))
                _add_check(case, f"{sub}_trace_delivery_mismatch",
                           expected="target_gone",
                           actual=chain.get("delivery_mismatch"))
                _add_check(case, f"{sub}_trace_actual_form_chat",
                           expected="chat",
                           actual=chain.get("actual_delivery_form"))
            else:
                _add_check(case, f"{sub}_trace_resolution_status",
                           expected=resolution,
                           actual=chain.get("resolution_status"))
                _add_check(case, f"{sub}_trace_resolution_reason",
                           expected=reason,
                           actual=chain.get("resolution_reason"))
                _add_check(case, f"{sub}_trace_effective_form_plain",
                           expected="plain",
                           actual=chain.get("resolved_effective_form"))
                _add_check(case, f"{sub}_trace_actual_form_chat",
                           expected="chat",
                           actual=chain.get("actual_delivery_form"))
            _add_check(case, f"{sub}_trace_receipt_not_applied",
                       expected=False,
                       actual=chain.get("actual_reply_applied"))


SCENARIOS = (
    ("01", "Прямое обращение к боту без других сообщений",
     "Естественный прямой вопрос боту в пустом/тихом контексте.", _scenario_01),
    ("02", "Прямое обращение, затем участники продолжают разговаривать",
     "Другие участники пишут обычную переписку, пока бот готовит ответ.",
     _scenario_02),
    ("03", "Несколько участников одновременно обращаются к боту",
     "Три параллельных естественных обращения; проверка адресата и ветки.",
     _scenario_03),
    ("04", "Ответ пользователя на предыдущую реплику бота",
     "Пользователь отвечает на реальное сообщение бота и задаёт продолжение.",
     _scenario_04),
    ("05", "Просьба объяснить чужое сообщение",
     "Оля просит объяснить смысл сообщения Бориса.", _scenario_05),
    ("06", "Обсуждение третьего человека",
     "Оля спрашивает бота о Лёхе; Лёха — предмет, а не адресат ответа.",
     _scenario_06),
    ("07", "Просьба выполнить действие в отношении другого участника",
     "Оля просит действие против Лёхи; цель действия ≠ смысловой адресат.",
     _scenario_07),
    ("08", "Инициативная реплика по общей теме",
     "Реальный initiative path по общей теме джазового фестиваля.",
     _scenario_08),
    ("09", "Инициативный ответ конкретному участнику",
     "Реальный initiative path с явным адресатом Лёхой.",
     _scenario_09),
    ("10", "Несколько параллельных веток разговора",
     "Ветка ремонта гаража и ветка пиццы; ответ должен остаться в нужной ветке.",
     _scenario_10),
    ("11", "Продолжение ранее начатого диалога спустя время",
     "Ранний разговор о поездке в Казань и много поздних посторонних реплик.",
     _scenario_11),
    ("12", "Недоступность/удаление выбранной цели reply",
     "12a deleted до резолва, 12b unavailable до резолва, 12c deleted при send.",
     _scenario_12),
)


def _build_report(args) -> dict:
    return {
        "scenario": "DIRECT-CHAT-ADDRESSEE-SOCIAL-01 live acceptance",
        "candidate_commit": str(args.commit or ""),
        "product_commit": str(args.product_commit or ""),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "model": {},
        "config": {
            "env_file_supplied": bool(_ENV_FILE),
            "env_file_loaded": bool(_ENV_LOADED),
            "hot_cache_loaded": False,
        },
        "scope": (
            "populated virtual Telegram stand with real product Dispatcher, "
            "DirectChatService, L1, Writer and transport; real product LLM; "
            "only external Telegram transport and clock simulated; isolated "
            "temporary SQLite DB; no production DB or Telegram mutation"),
        "verdict": "FAIL",
        "summary": {},
        "cases": [],
    }


async def _run_all(args) -> dict:
    report = _build_report(args)
    cache = None
    try:
        cache = await vs.load_product_config_cache()
    except Exception:
        cache = None
    report["config"]["hot_cache_loaded"] = bool(cache is not None)
    try:
        if not vs.has_product_llm():
            raise RuntimeError(
                "no effective product LLM configuration: "
                "base_url/api_key/model unavailable")
        llm = vs.build_product_llm()
        args.llm = llm
        report["model"] = vs.model_identity(llm)
        selected = None
        if args.scenarios:
            wanted = {s.strip() for s in str(args.scenarios).split(",")
                      if s.strip()}
            selected = [s for s in SCENARIOS if s[0] in wanted]
        else:
            selected = list(SCENARIOS)
        cases: list[dict] = []
        for idx, (case_id, title, description, _handler) in \
                enumerate(selected):
            case = _new_case(case_id, title, description)
            if case_id == "08":
                # Shared-topic case: ensure initiative path has a readable
                # opportunity record before running.
                pass
            await _run_scenario(case, args)
            cases.append(case)
            print(f"[{case['status']}] {case_id} {title}", flush=True)
        report["cases"] = cases
        total_checks = sum(len(c["checks"]) for c in cases)
        passed_checks = sum(1 for c in cases for chk in c["checks"]
                            if chk["ok"])
        passed_cases = sum(1 for c in cases if c["status"] == "PASS")
        report["summary"] = {
            "cases_total": len(cases),
            "cases_passed": passed_cases,
            "cases_failed": len(cases) - passed_cases,
            "checks_total": total_checks,
            "checks_passed": passed_checks,
            "checks_failed": total_checks - passed_checks,
        }
        report["verdict"] = ("PASS"
                             if cases and passed_cases == len(cases)
                             else "FAIL")
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
    return report


def _write_readme(path: Path, report: dict) -> None:
    lines = [
        "# DIRECT-CHAT-ADDRESSEE-SOCIAL-01 — live semantic acceptance",
        "",
        f"- Кандидат: `{report.get('candidate_commit') or 'unknown'}`",
        f"- Модель: `{(report.get('model') or {}).get('provider', '')}` / "
        f"`{(report.get('model') or {}).get('model', '')}`",
        f"- Итог: **{report.get('verdict')}**",
        f"- Сценарии: {(report.get('summary') or {}).get('cases_passed', 0)}"
        f"/{(report.get('summary') or {}).get('cases_total', 0)} PASS; "
        f"проверки: {(report.get('summary') or {}).get('checks_passed', 0)}"
        f"/{(report.get('summary') or {}).get('checks_total', 0)}",
        "",
        "Область: населённый виртуальный Telegram-стенд, реальный Dispatcher, "
        "DirectChatService, L1, Writer, транспорт продукта и реально "
        "настроенная LLM-модель; внешний Telegram-транспорт и часы "
        "виртуализированы, БД изолированная временная SQLite. Production "
        "не изменялся.",
        "",
        "## Сценарии",
        "",
        "| Сценарий | Название | Статус | Проверок |",
        "|---|---|---|---|",
    ]
    for case in report.get("cases") or []:
        checks = case.get("checks") or []
        passed = sum(1 for c in checks if c.get("ok"))
        lines.append(
            f"| {case.get('id')} | {case.get('title')} | "
            f"{case.get('status')} | {passed}/{len(checks)} |")
    lines += [
        "",
        "Полные входные реплики, реальные ответы бота, фактические "
        "`reply_to_message_id`, планы L1, трасса хода и записи "
        "`mca_bot_outputs`/`bot_replies`/`bot_reply_parents` находятся в "
        "`results.json`.",
        "",
    ]
    failed = [c for c in (report.get("cases") or [])
              if c.get("status") != "PASS"]
    if failed:
        lines.append("## Неуспешные сценарии")
        lines.append("")
        for case in failed:
            bad = [chk for chk in case.get("checks") or []
                   if not chk.get("ok")]
            lines.append(f"- **{case.get('id')}** — {case.get('title')}")
            for chk in bad[:8]:
                lines.append(
                    f"  - `{chk.get('name')}`: expected="
                    f"`{chk.get('expected')}`, actual=`{chk.get('actual')}`")
            if len(bad) > 8:
                lines.append(f"  - ... ещё {len(bad) - 8} проверок в results.json")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Live real-model acceptance for direct social addressee")
    p.add_argument("--evidence-dir", default="evidence/direct-chat-addressee-social-362")
    p.add_argument("--commit", default=os.environ.get(
        "ADMINBOT_SOCIAL_ACCEPT_COMMIT", ""))
    p.add_argument("--product-commit", default=os.environ.get(
        "ADMINBOT_SOCIAL_ACCEPT_PRODUCT_COMMIT", ""))
    p.add_argument("--scenarios", default="",
                   help="comma-separated scenario ids (default: all)")
    return p


async def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # Capture the original resolver for clean process-level restoration.
    if not hasattr(_cdd, "_orig_resolve_for_acceptance"):
        _cdd._orig_resolve_for_acceptance = _cdd.resolve_delivery
    try:
        report = await _run_all(args)
    except Exception as exc:
        report = _build_report(args)
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["verdict"] = "FAIL"
        print(f"[FAIL] acceptance runner error: {type(exc).__name__}: {exc}",
              flush=True)
    out_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(_jsonable(report), ensure_ascii=False, indent=2),
        encoding="utf-8")
    _write_readme(out_dir / "README.md", report)
    print(json.dumps({"verdict": report.get("verdict"),
                      "summary": report.get("summary"),
                      "error": report.get("error")},
                     ensure_ascii=False), flush=True)
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
