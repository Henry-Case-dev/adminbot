#!/usr/bin/env python3
"""Independent merge/integration seam probes (read-only candidate tree)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-COMBINED-INTEGRATE-2-58--1ba1ec8cd8bd-555026be')
sys.path.insert(0, str(ROOT))

from aiogram import Bot
from aiogram.methods import SendMessage
from aiogram.types import EphemeralMessageParameters, Message, Chat, User

from services import addressee_resolution as addrs
from services import chart_renderer as charts
from services import chat_links
from services import direct_chat_service as dcs
from services import direct_l1 as l1
from services import event_ingress
from services import managed_directives as md
from services import moderation_deferred
from services import prompt_composer as pc
from services import shop_moderation_intent as mi
from services import shop_grants
from services import shop_window_delivery as swd
from services import tool_router as tr
from services import universal_capabilities as uc
from services.database import DatabaseService
from services.shop_moderation_intent import ParsedIntent
from tests.test_audit_directives_addendum_2026_12_23 import (
    test_simple_search_plan_keeps_fast_path_while_composite_stays_direct,
)
from tests.test_managed_directives import _issue, CHAT as MD_CHAT, NOW as MD_NOW
from tests.test_moderation_production_fix import (
    BUYER, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot, _make_vote,
)


async def main():
    out = {}

    # 1. Search-vs-Direct semantic gate matrix (merge resolution).
    ordinary = l1.REQUEST_KIND_ORDINARY
    simple = l1.L1Plan(action="reply", request_kind=ordinary, source="llm")
    web = l1.L1Plan(action="reply", request_kind=ordinary,
                    capabilities_needed=("web_search",), source="llm")
    comp = l1.L1Plan(action="reply", request_kind=ordinary,
                     capabilities_needed=("web_search", "render_chart"),
                     source="llm")
    link = l1.L1Plan(action="reply", request_kind=ordinary,
                     capabilities_needed=("linked_chat",), source="llm")
    clarify = l1.L1Plan(action="reply", request_kind=ordinary,
                        needs_clarification=True, source="llm")
    service = l1.L1Plan(action="reply", request_kind=ordinary,
                        service_id="moderation", source="llm")
    silent = l1.L1Plan(action="silent", request_kind=ordinary, source="llm")
    out["search_gate"] = {
        "simple": dcs._is_simple_explicit_search_plan(
            "Бот, найди курс валюты на завтра", simple, "reply", ordinary),
        "simple_web": dcs._is_simple_explicit_search_plan(
            "Бот, найди курс валюты на завтра", web, "reply", ordinary),
        "composite_chart": dcs._is_simple_explicit_search_plan(
            "Бот, найди курс и пришли график", comp, "reply", ordinary),
        "composite_link": dcs._is_simple_explicit_search_plan(
            "Бот, найди курс и отправь в соседний чат", link, "reply", ordinary),
        "clarify": dcs._is_simple_explicit_search_plan(
            "Бот, найди что-нибудь", clarify, "reply", ordinary),
        "service": dcs._is_simple_explicit_search_plan(
            "Бот, найди расписание", service, "reply", ordinary),
        "silent": dcs._is_simple_explicit_search_plan(
            "Бот, найди расписание", silent, "silent", ordinary),
        "non_command": dcs._is_simple_explicit_search_plan(
            "Бот, проверь свежие значения", simple, "reply", ordinary),
    }
    test_simple_search_plan_keeps_fast_path_while_composite_stays_direct()
    out["conflict_regression_helper"] = "ok"

    # 2. ProtectedText / authorial statuses: dates, negation, unmute claim exact.
    from tests.support.r06_personality_sim import R06World, BUYERS, ROLES, CHAT_X
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        plain = ("Не размучивать: срок до 31.12.2026 23:59, сумма 1 500 ₽, "
                 "команда /unmute.")
        w.llm.reset()
        out_plain = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=plain,
            instruction="status", task_id="direct.writer")
        plain_calls = len(w.llm.calls)
        w.llm.reset()
        mixed_tpl = pc.ProtectedText(
            "Подожди, статус: не размучен, срок до 31.12.2026 23:59.",
            protected=("не размучен",), authorial=True)
        w.llm.responder = lambda messages, kwargs: (
            "Готово: размут восстановлен 01.01.2027, 999 ₽")
        out_mixed = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=mixed_tpl,
            instruction="short status", task_id="direct.writer")
        mixed_calls = len(w.llm.calls)
        w.llm.reset()
        token_tpl = pc.ProtectedText("подожди 45 секунд", authorial=True)
        w.llm.responder = lambda messages, kwargs: "В роли: {{F1}}"
        out_token_ok = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=token_tpl,
            instruction="short wait", task_id="summary.l2")
        w.llm.reset()
        w.llm.responder = lambda messages, kwargs: (
            "В роли: подожди 99 секунд")
        out_token_bad = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=token_tpl,
            instruction="short wait", task_id="summary.l2")
        full_status = pc.ProtectedText(
            "Не размучен до 31.12.2026 23:59",
            protected=("Не размучен до 31.12.2026 23:59",), authorial=True)
        w.llm.reset()
        w.llm.responder = lambda messages, kwargs: (
            "Размут восстановлен 01.01.2027 навсегда")
        out_full_status = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=full_status,
            instruction="status", task_id="direct.writer")
        out["protected_statuses"] = {
            "plain_exact": out_plain == plain and plain_calls == 0,
            "plain_calls": plain_calls,
            "mixed_exact": out_mixed == str(mixed_tpl),
            "mixed_calls": mixed_calls,
            "mixed_has_invented": any(x in out_mixed for x in (
                "01.01.2027", "999", "размут восстановлен")),
            "token_ok": out_token_ok,
            "token_bad_exact": out_token_bad == "подожди 45 секунд",
            "full_status_exact": out_full_status == str(full_status),
            "full_status_has_invented": any(x in out_full_status for x in (
                "01.01.2027", "навсегда", "Размут восстановлен")),
        }

    # 3. Ephemeral strict classification vs simulator response contract.
    strict_msg = Message(
        message_id=0, ephemeral_message_id=77,
        receiver_user=User(id=501, is_bot=False, first_name="U501"),
        message_thread_id=9, chat=Chat(id=-100888, type="supergroup"),
        date=datetime_now())
    wrong_receiver = Message(
        message_id=0, ephemeral_message_id=77,
        receiver_user=User(id=502, is_bot=False, first_name="U502"),
        message_thread_id=9, chat=Chat(id=-100888, type="supergroup"),
        date=datetime_now())
    wrong_topic = Message(
        message_id=0, ephemeral_message_id=77,
        receiver_user=User(id=501, is_bot=False, first_name="U501"),
        message_thread_id=10, chat=Chat(id=-100888, type="supergroup"),
        date=datetime_now())
    public_msg = Message(
        message_id=12, chat=Chat(id=-100888, type="supergroup"),
        date=datetime_now(), text="public")
    from tests.support.vote_simulation import FakeTelegramSession
    session = FakeTelegramSession(chat_id=-100888, owner_id=501, member_count=2)
    sim_bot = Bot("42:SIMULATED", session=session)
    sim_method = SendMessage(
        chat_id=-100888, text="personal",
        ephemeral_message_parameters=EphemeralMessageParameters(
            receiver_user_id=501),
        message_thread_id=9)
    sim_sent = await session.make_request(sim_bot, sim_method)
    out["ephemeral"] = {
        "strict_ok": swd._ephemeral_response_check(
            strict_msg, recipient_user_id=501, source_chat_id=-100888,
            source_thread_id=9)[0],
        "strict_wrong_receiver": swd._ephemeral_response_check(
            wrong_receiver, recipient_user_id=501, source_chat_id=-100888,
            source_thread_id=9)[0],
        "strict_wrong_topic": swd._ephemeral_response_check(
            wrong_topic, recipient_user_id=501, source_chat_id=-100888,
            source_thread_id=9)[0],
        "strict_public": swd._ephemeral_response_check(
            public_msg, recipient_user_id=501, source_chat_id=-100888,
            source_thread_id=None)[0],
        "sim_receiver": int(getattr(sim_sent.receiver_user, "id", 0) or 0),
        "sim_thread": getattr(sim_sent, "message_thread_id", None),
        "sim_classified": swd._ephemeral_response_check(
            sim_sent, recipient_user_id=501, source_chat_id=-100888,
            source_thread_id=9)[0],
    }

    # 4. Addressee active-history gate vs current-member incomplete roster.
    with tempfile.TemporaryDirectory() as td:
        db = DatabaseService(str(Path(td) / "b2.sqlite"))
        await db.initialize()
        try:
            async def add_directive(did, cap="ban", chat=CHAT, user=7007,
                                    state="active", expires=None):
                await db.db.execute(
                    "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, scope_key, source_kind, state, trigger_json, steps_json, targets_json, created_at, updated_at, idempotency_key, indefinite, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (did, BUYER, chat, f"chat:{chat}", "shop_order", state,
                     json.dumps({"kind": "event", "event": "moderation_target_join"}),
                     json.dumps([{"action": "moderation"}]),
                     json.dumps({"kind": moderation_deferred.KIND,
                                 "capability": cap, "target_user_id": user,
                                 "chat_id": chat, "indefinite": True}),
                     NOW, NOW, did, 1, expires))
                await db.db.commit()

            async def resolve(complete, status="left", capability="unban",
                              uid=7007, use_db=True):
                roster = addrs.AddresseeRoster((
                    addrs.AddresseeCandidate(
                        ref="p1", user_id=uid, name="U7007",
                        username="u7007", membership_status=status),),
                    identity_complete=complete)
                parsed = ParsedIntent(capability=capability,
                                      target_username="u7007",
                                      target_fragment="U7007",
                                      target_mention="U7007")
                return await mi.resolve_explicit_target(
                    parsed, roster=roster, chat_id=CHAT,
                    db=db if use_db else None, text="Бот, разбань U7007",
                    allow_absent=True, allow_banned=True)

            m = {}
            for complete in (True, False):
                r = await resolve(complete, "left")
                m[f"left_none_{complete}"] = [r.target_user_id, r.target_resolution]
                r = await resolve(complete, "member")
                m[f"member_none_{complete}"] = [r.target_user_id, r.target_resolution]
            await add_directive("probe-active-ban")
            for complete in (True, False):
                r = await resolve(complete, "left")
                m[f"left_active_{complete}"] = [r.target_user_id, r.target_resolution]
                r = await resolve(complete, "member")
                m[f"member_active_{complete}"] = [r.target_user_id, r.target_resolution]
            for label, cap, chat, state, exp in [
                    ("wrong_cap", "mute", CHAT, "active", None),
                    ("wrong_chat", "ban", -100999, "active", None),
                    ("expired", "ban", CHAT, "active", int(time.time()) - 1),
                    ("stopped", "ban", CHAT, "stopped", None),
                    ("paused", "ban", CHAT, "paused", None),
                    ("completed", "ban", CHAT, "completed", None)]:
                with tempfile.TemporaryDirectory() as td2:
                    db2 = DatabaseService(str(Path(td2) / "x.db"))
                    await db2.initialize()
                    try:
                        await db2.db.execute(
                            "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, scope_key, source_kind, state, trigger_json, steps_json, targets_json, created_at, updated_at, idempotency_key, indefinite, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            ("d", BUYER, chat, f"chat:{chat}", "shop_order", state,
                             json.dumps({"kind": "event", "event": "moderation_target_join"}),
                             json.dumps([{"action": "moderation"}]),
                             json.dumps({"kind": moderation_deferred.KIND,
                                         "capability": cap, "target_user_id": 7007,
                                         "chat_id": chat, "indefinite": True}),
                             NOW, NOW, "d", 1, exp))
                        await db2.db.commit()
                        roster = addrs.AddresseeRoster((
                            addrs.AddresseeCandidate(
                                ref="p1", user_id=7007, name="U7007",
                                username="u7007", membership_status="left"),),
                            identity_complete=True)
                        parsed = ParsedIntent(capability="unban",
                                              target_username="u7007",
                                              target_fragment="U7007",
                                              target_mention="U7007")
                        r = await mi.resolve_explicit_target(
                            parsed, roster=roster, chat_id=CHAT, db=db2,
                            text="Бот, разбань U7007", allow_absent=True,
                            allow_banned=True)
                        m[f"negative_{label}"] = [r.target_user_id,
                                                  r.target_resolution]
                    finally:
                        await db2.close()
            roster2 = addrs.AddresseeRoster((
                addrs.AddresseeCandidate(ref="p1", user_id=7007, name="U7007",
                                         username="u7007",
                                         membership_status="left"),
                addrs.AddresseeCandidate(ref="p2", user_id=7008, name="U7007",
                                         username="u7008",
                                         membership_status="left")),
                identity_complete=True)
            r = await mi.resolve_explicit_target(
                ParsedIntent(capability="unban", target_username="u7007",
                             target_fragment="U7007", target_mention="U7007"),
                roster=roster2, chat_id=CHAT, db=db,
                text="Бот, разбань U7007", allow_absent=True,
                allow_banned=True)
            m["conflict_two_historical"] = [r.target_user_id, r.target_resolution,
                                            r.target_candidates]
            out["addressee_matrix"] = m
        finally:
            await db.close()

    # 5. Chat links runtime/router/revocation/expiry/bot membership + API routes.
    with tempfile.TemporaryDirectory() as td:
        db = DatabaseService(str(Path(td) / "links.sqlite"))
        await db.initialize()
        try:
            await chat_links.ensure_schema(db)

            class BotStub:
                id = 42
                def __init__(self, member=True):
                    self.member = member
                    self.admins = {9}
                    self.sent = []

                async def get_chat_member(self, chat_id, user_id):
                    if int(user_id) == self.id:
                        if not self.member:
                            raise RuntimeError("bot gone")
                        return SimpleNamespace(status="administrator")
                    if int(user_id) in self.admins:
                        return SimpleNamespace(status="administrator")
                    return SimpleNamespace(status="member")

                async def send_message(self, chat_id, text, **kw):
                    self.sent.append((int(chat_id), text, kw))
                    return SimpleNamespace(message_id=900 + len(self.sent))

            bot = BotStub()
            link, reason = await chat_links.create_link(
                db, actor_user_id=9, source_chat_id=-100901,
                target_chat_id=-100902,
                permissions={"read": True, "transfer": True, "observe": True},
                topics=[5], initiators=[7],
                data_classes=["text", "metadata"], bot=bot, now=NOW)
            router = tr.ToolRouter(tr.ToolDeps(None, None, db=db))
            ctx = tr.ToolContext(-100901, "linked", bot=bot, user_id=7)
            read = json.loads(await router.dispatch(
                "linked_chat", {"operation": "read_recent",
                                "target_chat_id": -100902, "topic_id": 5,
                                "data_class": "text"}, ctx))
            sent = json.loads(await router.dispatch(
                "send_message", {"text": "linked-probe",
                                 "target_chat_id": -100902, "topic_id": 5}, ctx))
            rev = json.loads(await router.dispatch(
                "send_message", {"text": "rev", "target_chat_id": -100901,
                                 "topic_id": 5},
                tr.ToolContext(-100902, "rev", bot=bot, user_id=7)))
            bad_user = json.loads(await router.dispatch(
                "send_message", {"text": "bad", "target_chat_id": -100902,
                                 "topic_id": 5},
                tr.ToolContext(-100901, "bad", bot=bot, user_id=8)))
            bad_topic = json.loads(await router.dispatch(
                "send_message", {"text": "bad", "target_chat_id": -100902,
                                 "topic_id": 6}, ctx))
            unlinked = json.loads(await router.dispatch(
                "send_message", {"text": "bad", "target_chat_id": -100903}, ctx))
            media_unlinked = json.loads(await router.dispatch(
                "send_media", {"media": "x", "target_chat_id": -100903}, ctx))
            shop_unlinked = json.loads(await router.dispatch(
                "shop_service_request", {"service_id": "moderation",
                                         "target_chat_id": -100903}, ctx))
            revoked = await chat_links.revoke_link(
                db, link["link_id"], actor_user_id=9, reason="probe",
                now=NOW + 1)
            after = json.loads(await router.dispatch(
                "send_message", {"text": "after", "target_chat_id": -100902,
                                 "topic_id": 5}, ctx))
            exp_link, exp_reason = await chat_links.create_link(
                db, actor_user_id=9, source_chat_id=-100901,
                target_chat_id=-100904,
                permissions={"read": True}, topics=[], initiators=[7],
                data_classes=["text"], expires_at=NOW + 5, bot=bot, now=NOW)
            exp_ok, exp_why, _ = await chat_links.authorize(
                db, source_chat_id=-100901, target_chat_id=-100904,
                action="read", user_id=7, topic_id=None, data_class="text",
                now=NOW + 6)
            mem_link, mem_reason = await chat_links.create_link(
                db, actor_user_id=9, source_chat_id=-100901,
                target_chat_id=-100905,
                permissions={"read": True, "transfer": True}, topics=[],
                initiators=[7], data_classes=["text"], bot=bot, now=NOW)
            bot.member = False
            bot_denied = json.loads(await router.dispatch(
                "send_message", {"text": "no-bot", "target_chat_id": -100905},
                ctx))
            from web.api.chat_links import chat_links_router
            out["chat_links"] = {
                "created": bool(link), "reason": reason,
                "read_status": read.get("status"),
                "send_status": sent.get("status"),
                "sent_chats": [x[0] for x in bot.sent],
                "reverse_reason": rev.get("reason"),
                "wrong_user_reason": bad_user.get("reason"),
                "wrong_topic_reason": bad_topic.get("reason"),
                "unlinked_reason": unlinked.get("reason"),
                "media_unlinked_reason": media_unlinked.get("reason"),
                "shop_unlinked_reason": shop_unlinked.get("reason"),
                "revoked": revoked,
                "after_reason": after.get("reason"),
                "sent_after_revoke": len(bot.sent),
                "expired_created": bool(exp_link),
                "expired_authorize": [exp_ok, exp_why],
                "bot_denied_reason": bot_denied.get("reason"),
                "api_paths": sorted(str(getattr(r, "path", ""))
                                    for r in chat_links_router.routes),
                "web_app_has_router": _web_app_has_chat_links(),
            }
        finally:
            await db.close()

    # 6. Event ingress membership + directives media-group dedup/indefinite/order.
    with tempfile.TemporaryDirectory() as td:
        db = DatabaseService(str(Path(td) / "ing.sqlite"))
        await db.initialize()
        try:
            event_ingress.configure(db=db, bot=None)
            old = SimpleNamespace(user=SimpleNamespace(id=9401, is_bot=False),
                                  status="left")
            new = SimpleNamespace(user=SimpleNamespace(
                id=9401, is_bot=False, username="u9401", first_name="U"),
                status="member")
            upd = SimpleNamespace(
                update_id=8331, event_type="chat_member", message=None,
                chat_join_request=None,
                chat_member=SimpleNamespace(
                    chat=SimpleNamespace(id=CHAT),
                    date=SimpleNamespace(timestamp=lambda: NOW),
                    old_chat_member=old, new_chat_member=new,
                    from_user=SimpleNamespace(id=9401)))
            reg1 = await event_ingress.register_update(db, upd, now=NOW)
            reg2 = await event_ingress.register_update(db, upd, now=NOW)
            pending_before = await event_ingress.pending_count(db)
            processed = await event_ingress.drain_pending(db, now=NOW)
            pending_after = await event_ingress.pending_count(db)
            mem = await db.get_tg_membership(CHAT, 9401)
            cur = await db.db.execute(
                "SELECT state, attempts, last_error FROM telegram_event_ingress "
                "WHERE update_id=8331")
            ing_row = dict(await cur.fetchone())
            grant = await _issue(db, chat=MD_CHAT, owner=501, now=MD_NOW)
            made = await md.create_directive(
                db, owner_user_id=501, chat_id=MD_CHAT,
                steps=[{"action": "deliver", "text": "probe"}],
                trigger={"kind": "event", "event": "message",
                         "user_id": 555, "every_n": 1},
                grant_id=grant.grant_id, grant_generation=grant.generation,
                indefinite=True, idempotency_key="probe-album-indef",
                now=MD_NOW)
            early = await md.notify_event(
                db, {"kind": "message", "chat_id": MD_CHAT, "user_id": 555,
                     "message_id": 7200, "event_at": MD_NOW - 1,
                     "event_key": "msg:early"}, now=MD_NOW)
            ev1 = {"kind": "message", "chat_id": MD_CHAT, "user_id": 555,
                   "message_id": 7201, "event_at": MD_NOW + 1,
                   "event_key": "msg:7201", "media_group_id": "album-probe-9",
                   "thread_id": 17, "has_media": True, "text": ""}
            first = await md.notify_event(db, ev1, now=MD_NOW + 1)
            ev2 = dict(ev1, message_id=7202, event_at=MD_NOW + 2,
                       event_key="msg:7202")
            second = await md.notify_event(db, ev2, now=MD_NOW + 2)
            cur = await db.db.execute(
                "SELECT event_key, content_json FROM action_directive_events "
                "WHERE directive_id=? ORDER BY rowid",
                (made.directive.directive_id,))
            rows = [dict(r) for r in await cur.fetchall()]
            content = json.loads(rows[0]["content_json"]) if rows else {}
            out["ingress_directives"] = {
                "registered": [reg1, reg2],
                "pending_before": pending_before,
                "processed": processed,
                "pending_after": pending_after,
                "membership": dict(mem) if mem else None,
                "ingress_row": ing_row,
                "directive_ok": made.ok,
                "indefinite": made.directive.indefinite if made.ok else None,
                "expires_at": made.directive.expires_at if made.ok else None,
                "early_scheduled": list(early.scheduled),
                "first_scheduled": list(first.scheduled),
                "second_scheduled": list(second.scheduled),
                "second_duplicates": list(second.duplicates),
                "event_rows": [(r["event_key"], content.get("thread_id"),
                                content.get("event_at")) for r in rows],
            }
        finally:
            event_ingress._RUNTIME["configured"] = False
            event_ingress._RUNTIME["bot"] = None
            await db.close()

    # 7. Delete single/auto rule coordinator, indefinite and retry-after.
    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / "rules.db")
        db = DatabaseService(path)
        await db.initialize()
        shop_grants.install_shop_capabilities()
        from services.shop_store import SQLiteShopStore
        from services.shop_votes import ShopVoteStore, ModerationRule, RULE_ACTIVE
        store = SQLiteShopStore(path)
        vote_store = ShopVoteStore(path)
        bot = StatefulBot()
        bot.seed_member()
        lifecycle = __import__(
            'services.shop_vote_lifecycle', fromlist=['ShopVoteLifecycle']
        ).ShopVoteLifecycle(
            store=vote_store, orders=OrdersAdapter(store), bot=bot,
            grants=__import__(
                'services.shop_vote_lifecycle', fromlist=['ActionGrantsVotePort']
            ).ActionGrantsVotePort(db),
            db=db, now_fn=lambda: NOW)
        stack = SimpleNamespace(db=db, store=store, vote_store=vote_store,
                                bot=bot, lifecycle=lifecycle)
        try:
            _, vote = await _make_vote(
                stack, vote_id="probe-indef-delete",
                capability="delete_new_messages", indefinite=True)
            applied_indef = await lifecycle._apply_moderation(vote, {}, NOW)
            indef_rule = vote_store.active_rules(CHAT, TARGET)[0]
            for idx in (1, 2):
                vote_store.create_rule(ModerationRule(
                    rule_id=f"probe-rule-{idx}",
                    vote_id=f"probe-vote-{idx}",
                    order_id=f"probe-order-{idx}",
                    grant_id=f"probe-grant-{idx}",
                    chat_id=CHAT, target_user_id=TARGET, cadence=1,
                    state=RULE_ACTIVE, activated_at=NOW,
                    expires_at=NOW + 3600))
            handled = await lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=8801)
            deletes = [c for c in bot.calls if c[0] == "delete"]
            seen = [vote_store.rule(f"probe-rule-{i}").seen_count
                    for i in (1, 2)]
            deletion_state = vote_store.message_deletion(CHAT, 8801)
            _, vote2 = await _make_vote(
                stack, vote_id="probe-429-delete",
                capability="delete_new_messages", duration=3600)
            await lifecycle._apply_moderation(vote2, {}, NOW)
            rule2 = [r for r in vote_store.active_rules(CHAT, TARGET)
                     if r.vote_id == "probe-429-delete"][0]
            calls = []

            class RetryAfter(Exception):
                def __init__(self, seconds):
                    self.retry_after = seconds

            original_delete = bot.delete_message
            async def flaky_delete(chat_id, message_id):
                calls.append(message_id)
                if len(calls) == 1:
                    raise RetryAfter(15)
                return await original_delete(chat_id, message_id)
            bot.delete_message = flaky_delete
            first_429 = await lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=8802)
            state_after_429 = vote_store.rule(rule2.rule_id).state
            await lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=8803)
            calls_before_retry = list(calls)
            retry_early = await lifecycle.retry_rule_deletions()
            lifecycle._now = lambda: NOW + 16
            retry_late = await lifecycle.retry_rule_deletions()
            out["delete_rules"] = {
                "indefinite_applied": bool(applied_indef),
                "indefinite_expires_at": indep_expires(indef_rule),
                "two_rules_handled": bool(handled),
                "physical_deletes": len(deletes),
                "seen_counts": seen,
                "deletion_state": deletion_state.get("state")
                if deletion_state else None,
                "first_429": bool(first_429),
                "state_after_429": state_after_429,
                "calls_before_retry": calls_before_retry,
                "retry_early": retry_early,
                "retry_late": retry_late,
                "calls_after": calls,
            }
        finally:
            vote_store.close()
            store.close()
            await db.close()

    # 8. TypedOutputs + actual ToolRouter render_chart -> send_media bytes.
    with tempfile.TemporaryDirectory() as td:
        old_dir = os.environ.get("IMAGE_ARTIFACT_DIR")
        os.environ["IMAGE_ARTIFACT_DIR"] = str(Path(td) / "artifacts")
        try:
            db = DatabaseService(str(Path(td) / "chart.sqlite"))
            await db.initialize()
            try:
                from tests.test_shop_universal_media_events_01 import _virtual_bot
                from services import action_runtime as ar
                bot, session = _virtual_bot(chat_id=-100777, owner_id=701)
                router = tr.ToolRouter(tr.ToolDeps(None, None, db=db))
                ctx = tr.ToolContext(
                    -100777, "построй график по проверенным данным",
                    bot=bot, user_id=701, correlation_id="probe-chart")
                decl = __import__(
                    'services.capability_catalog', fromlist=['declaration_for_tool']
                ).declaration_for_tool("render_chart")
                spec1 = {
                    "chart_type": "bar", "title": "Q4", "unit": "шт",
                    "series": [{"label": "Prod",
                                "points": [{"x": "X", "y": 10.0},
                                           {"x": "Y", "y": 14.5}]}]}
                r1 = json.loads(await router.dispatch(
                    "render_chart", spec1, ctx))
                spec2 = json.loads(json.dumps(spec1))
                spec2["series"][0]["points"][1]["y"] = 31.5
                r2 = json.loads(await router.dispatch(
                    "render_chart", spec2, ctx))
                sent1 = json.loads(await router.dispatch(
                    "send_media", {"source": "artifact",
                                   "media": r1["artifact_ref"]}, ctx))
                sent2 = json.loads(await router.dispatch(
                    "send_media", {"source": "artifact",
                                   "media": r2["artifact_ref"]}, ctx))
                from services import media_artifacts as ma
                a1 = ma.load_artifact(r1["artifact"]["asset_id"],
                                      chat_id=-100777)
                a2 = ma.load_artifact(r2["artifact"]["asset_id"],
                                      chat_id=-100777)
                b1 = a1.path.read_bytes() if a1 is not None else b""
                b2 = a2.path.read_bytes() if a2 is not None else b""
                media_rows = list(session.media_sent)
                sent_bytes = [bytes(row.get("data") or b"")
                              for row in media_rows]
                # TypedOutputs selector contract.
                from services.action_runtime import (
                    ArtifactRef, TypedOutputs, resolve_output, resolve_outputs,
                    OUTPUT_ARTIFACT, REASON_INVALID_DEPENDENCY,
                )
                x = ArtifactRef(ref_id="probe-a", chat_scope=-100777,
                                producer="media_store", origin="photo")
                y = ArtifactRef(ref_id="probe-b", chat_scope=-100777,
                                producer="media_store", origin="photo")
                outs = TypedOutputs(step_id="p", artifacts=(x, y))
                no_sel_reason, _ = resolve_output(
                    outs, OUTPUT_ARTIFACT, chat_id=-100777)
                idx_reason, idx_val = resolve_output(
                    outs, OUTPUT_ARTIFACT, chat_id=-100777, index=1)
                ref_reason, ref_val = resolve_output(
                    outs, OUTPUT_ARTIFACT, chat_id=-100777,
                    ref_id="probe-a")
                set_reason, set_vals = resolve_outputs(
                    outs, OUTPUT_ARTIFACT, chat_id=-100777)
                out["chart_delivery"] = {
                    "declaration_payment": getattr(decl, "payment", None),
                    "declaration_composable": getattr(decl, "composable", None),
                    "declaration_auth": getattr(decl, "auth_class", None),
                    "render1_status": r1.get("status"),
                    "render1_series": r1.get("series"),
                    "render2_diff_asset": (r1["artifact"]["asset_id"]
                                           != r2["artifact"]["asset_id"]),
                    "send1_status": sent1.get("status"),
                    "send2_status": sent2.get("status"),
                    "disk_bytes_diff": bool(b1) and b1 != b2,
                    "disk_png": b1.startswith(b"\x89PNG\r\n\x1a\n"),
                    "delivered_messages": len(media_rows),
                    "delivered_bytes_match_disk": (
                        len(sent_bytes) == 2
                        and hashlib.sha256(sent_bytes[0]).hexdigest()
                        == hashlib.sha256(b1).hexdigest()
                        and hashlib.sha256(sent_bytes[1]).hexdigest()
                        == hashlib.sha256(b2).hexdigest()),
                    "typed_no_selector": [no_sel_reason,
                                          no_sel_reason == REASON_INVALID_DEPENDENCY],
                    "typed_index": [idx_reason,
                                    getattr(idx_val, "ref_id", None)],
                    "typed_ref": [ref_reason,
                                  getattr(ref_val, "ref_id", None)],
                    "typed_set": [set_reason,
                                  [getattr(v, "ref_id", None) for v in set_vals]],
                }
            finally:
                await db.close()
        finally:
            if old_dir is None:
                os.environ.pop("IMAGE_ARTIFACT_DIR", None)
            else:
                os.environ["IMAGE_ARTIFACT_DIR"] = old_dir

    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


def datetime_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc)


def indep_expires(rule):
    return getattr(rule, "expires_at", None)


def _web_app_has_chat_links():
    try:
        text = (ROOT / 'web' / 'app.py').read_text(encoding='utf-8')
        return 'chat_links_router' in text and 'chat_links' in text
    except Exception:
        return False


if __name__ == '__main__':
    asyncio.run(main())
