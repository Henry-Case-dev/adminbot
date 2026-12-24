"""Round-1 review blockers: chat links runtime/UI API, historical unban,
durable membership ingress and real ToolRouter chart combination."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import action_continuations as continuations
from services import action_grants as grants
from services import addressee_resolution as addrs
from services import chat_links
from services import event_ingress
from services import lore_runtime
from services import managed_directives as md
from services import moderation_deferred
from services import shop_moderation_intent as moderation
from services.database import DatabaseService
from services.shop_moderation_intent import ParsedIntent
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services import capability_catalog
from tests.test_moderation_production_fix import (
    BUYER, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot,
)
from services import shop_grants
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import ShopVoteStore


class LinkBot:
    id = 42

    def __init__(self, *, admins=None, member_chats=None):
        self.admins = set(admins or ())
        self.member_chats = set(member_chats or (-1001, -1002))
        self.sent = []
        self._mid = 1000

    async def get_chat_member(self, chat_id, user_id):
        cid = int(chat_id)
        uid = int(user_id)
        if uid == self.id:
            if cid not in self.member_chats:
                raise RuntimeError("chat not found")
            return SimpleNamespace(status="administrator", is_member=True,
                                   user=SimpleNamespace(id=uid, is_bot=True))
        if (cid, uid) in self.admins or uid == 9:
            return SimpleNamespace(status="administrator", is_member=True,
                                   user=SimpleNamespace(id=uid, is_bot=False))
        return SimpleNamespace(status="member", is_member=True,
                               user=SimpleNamespace(id=uid, is_bot=False))

    async def send_message(self, chat_id, text, **kwargs):
        self._mid += 1
        self.sent.append({"chat_id": int(chat_id), "text": text, **kwargs})
        return SimpleNamespace(message_id=self._mid)


@pytest_asyncio.fixture()
async def link_db(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    db = DatabaseService(str(tmp_path / "links.sqlite"))
    await db.initialize()
    await chat_links.ensure_schema(db)
    yield db
    await db.close()


async def _seed_confirmation(db, order_id, *, revision=1, action="mute"):
    from services.shop_store import SHOP_ORDERS_DDL
    await db.db.execute(SHOP_ORDERS_DDL)
    quote = json.dumps({
        "terms": {
            "checkout_confirmation": {
                "revision": int(revision),
                "action": str(action),
            },
        },
    })
    stamp = "2026-12-23T00:00:00+00:00"
    await db.db.execute(
        "INSERT OR REPLACE INTO shop_orders (order_id, product_key, "
        "buyer_user_id, chat_id, origin_chat_id, status, financial_state, "
        "draft_revision, version, quote_json, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (str(order_id), "moderation", 7, -1001, -1001, "completed",
         "zero_price", 0, 1, quote, stamp, stamp))
    await db.db.commit()


@pytest.mark.asyncio
async def test_chat_links_toolrouter_enforces_direction_scope_and_revocation(
        link_db):
    db = link_db
    bot = LinkBot()
    await db.db.execute(
        "INSERT INTO smart_messages (chat_id, tg_message_id, text, timestamp, "
        "media_type, thread_id) VALUES (?,?,?,?,?,?)",
        (-1002, 501, "разрешённый текст", NOW, "text", 5))
    await db.db.execute(
        "INSERT INTO smart_messages (chat_id, tg_message_id, text, timestamp, "
        "media_type, thread_id) VALUES (?,?,?,?,?,?)",
        (-1002, 502, "секрет другой темы", NOW, "text", 6))
    await db.db.commit()
    link, reason = await chat_links.create_link(
        db, actor_user_id=9, source_chat_id=-1001, target_chat_id=-1002,
        permissions={"read": True, "analyze": True, "transfer": True,
                     "publish_result": True},
        topics=[5], initiators=[7], data_classes=["text"],
        actions=["read", "analyze", "transfer", "publish_result"],
        bot=bot, now=NOW)
    assert link is not None, reason
    router = ToolRouter(ToolDeps(None, None, db=db))

    ctx = ToolContext(-1001, "прочитай связанный чат", bot=bot, user_id=7)
    out = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "text"}, ctx))
    assert out["status"] == "ok", out
    assert "разрешённый текст" in out["messages"][0]["text"]
    assert "секрет другой темы" not in json.dumps(out, ensure_ascii=False)
    assert "разрешённый текст" in json.dumps(out, ensure_ascii=False)
    # Wrong topic / unlinked initiator / wrong data class are rejected.
    bad_topic = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 6, "data_class": "text"}, ctx))
    assert bad_topic["status"] == "error" and bad_topic["reason"]
    ctx_other = ToolContext(-1001, "прочитай", bot=bot, user_id=8)
    bad_user = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "text"}, ctx_other))
    assert bad_user["status"] == "error"
    bad_class = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "media"}, ctx))
    assert bad_class["status"] == "error"
    # Reverse direction and unlinked chat are not implied.
    reverse = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1001,
        "topic_id": 5, "data_class": "text"},
        ToolContext(-1002, "обратно", bot=bot, user_id=7)))
    assert reverse["status"] == "error"
    unlinked = json.loads(await router.dispatch("send_message", {
        "text": "нельзя", "target_chat_id": -1003}, ctx))
    assert unlinked["status"] == "error"
    # Transfer to the linked target works; source chat gets no duplicate send.
    sent = json.loads(await router.dispatch("send_message", {
        "text": "передано", "target_chat_id": -1002, "topic_id": 5}, ctx))
    assert sent["status"] == "success", sent
    assert bot.sent[-1]["chat_id"] == -1002
    assert bot.sent[-1]["message_thread_id"] == 5
    assert all(item["chat_id"] != -1001 for item in bot.sent)
    # Revocation stops future calls immediately.
    assert await chat_links.revoke_link(
        db, link["link_id"], actor_user_id=9, reason="stop", now=NOW + 1)
    revoked = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "text"}, ctx))
    assert revoked["status"] == "error"


@pytest.mark.asyncio
async def test_link_revocation_cancels_dependent_continuation_after_restart(
        link_db):
    db = link_db
    bot = LinkBot()
    link, _ = await chat_links.create_link(
        db, actor_user_id=9, source_chat_id=-1001, target_chat_id=-1002,
        permissions={"transfer": True}, topics=[5], initiators=[7],
        data_classes=["text"], bot=bot, now=NOW)
    dep = await continuations.register_continuation(
        db, chat_id=-1001, user_id=7,
        remaining_steps=[{"step_id": "send", "tool": "send_message",
                          "arguments": {"text": "dep"}}],
        link_id=link["link_id"], link_action="transfer",
        source_chat_id=-1001, target_chat_id=-1002, thread_id=5,
        link_topic_id=5, data_class="text", now=NOW)
    independent = await continuations.register_continuation(
        db, chat_id=-1001, user_id=7,
        remaining_steps=[{"step_id": "own", "tool": "send_message",
                          "arguments": {"text": "own"}}],
        checkout_kind="intake", checkout_id="own-checkout",
        order_intent_id="own-order", checkout_chat_id=-1001,
        checkout_revision=1, checkout_action="mute",
        now=NOW)
    assert dep and independent
    await _seed_confirmation(db, "own-order", revision=1, action="mute")
    assert await chat_links.revoke_link(
        db, link["link_id"], actor_user_id=9, reason="revoke", now=NOW + 2)
    # Fresh object/store sees cancellation persisted; reopen db after restart.
    deps = await chat_links.list_link_dependents(db, link["link_id"])
    assert deps[0]["state"] == "cancelled"
    calls = []

    class Router:
        async def dispatch(self, name, arguments, context):
            calls.append((name, arguments, context.chat_id))
            return json.dumps({"status": "success", "message_id": 81,
                               "chat_id": -1001})

    outcomes = await continuations.resume_for_target(
        db, chat_id=-1001, user_id=7, router=Router(), bot=bot,
        continuation_id=independent,
        action_result={"status": "success", "ref": "confirmed"}, now=NOW + 3)
    states = {item["continuation_id"]: item["state"] for item in outcomes}
    assert states[independent] == "done"
    assert states.get(dep) in (None, "cancelled")
    assert [c[1]["text"] for c in calls] == ["own"]
    # A new independent task still works.
    live = await continuations.register_continuation(
        db, chat_id=-1001, user_id=7,
        remaining_steps=[{"step_id": "later", "tool": "send_message",
                          "arguments": {"text": "later"}}],
        checkout_kind="intake", checkout_id="late-checkout",
        order_intent_id="late-order", checkout_chat_id=-1001,
        checkout_revision=1, checkout_action="mute", now=NOW + 4)
    await _seed_confirmation(db, "late-order", revision=1, action="mute")
    actions = await continuations.resume_for_target(
        db, chat_id=-1001, user_id=7, router=Router(), bot=bot,
        continuation_id=live,
        action_result={"status": "success", "ref": "later-confirmed"},
        now=NOW + 5)
    assert any(item["continuation_id"] == live and item["state"] == "done"
               for item in actions)


@pytest.mark.asyncio
async def test_chat_links_observe_events_permission_and_no_participant_leak(
        link_db):
    db = link_db
    bot = LinkBot()
    link, reason = await chat_links.create_link(
        db, actor_user_id=9, source_chat_id=-1001, target_chat_id=-1002,
        permissions={"observe": True}, topics=[5], initiators=[7],
        data_classes=["metadata"], bot=bot, now=NOW)
    assert link is not None, reason
    await event_ingress.ensure_schema(db)
    await db.db.execute(
        "INSERT INTO telegram_event_ingress (update_id, event_key, "
        "event_type, chat_id, user_id, message_id, event_time, payload_json, "
        "state, attempts, last_error, received_at, processed_at) "
        "VALUES (?,?,?,?,?,?,?,?, 'processed',0,'',?,NULL)",
        (77, "msg:1", "message", -1002, 999, 501, NOW,
         json.dumps({"kind": "photo", "media_kind": "photo", "thread_id": 5,
                     "user_id": 999, "username": "secret_name",
                     "first_name": "Secret", "text": "private text"}),
         NOW))
    await db.db.commit()
    router = ToolRouter(ToolDeps(None, None, db=db))
    ctx = ToolContext(-1001, "наблюдай события", bot=bot, user_id=7)
    out = json.loads(await router.dispatch("linked_chat", {
        "operation": "observe_events", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "metadata"}, ctx))
    assert out["status"] == "ok", out
    assert out["events"][0]["event_type"] == "message"
    dumped = json.dumps(out, ensure_ascii=False)
    assert "secret_name" not in dumped and "Secret" not in dumped
    assert "private text" not in dumped
    # Separate permission: observe does not grant reading message contents.
    read = json.loads(await router.dispatch("linked_chat", {
        "operation": "read_recent", "target_chat_id": -1002,
        "topic_id": 5, "data_class": "text"}, ctx))
    assert read["status"] == "error"
    assert read["reason"] == "action_not_linked"


@pytest.mark.asyncio
async def test_link_revocation_and_denial_survive_real_db_reopen(tmp_path):
    path = str(tmp_path / "link-restart.sqlite")
    bot = LinkBot()
    db1 = DatabaseService(path)
    await db1.initialize()
    await chat_links.ensure_schema(db1)
    link, reason = await chat_links.create_link(
        db1, actor_user_id=9, source_chat_id=-1001, target_chat_id=-1002,
        permissions={"transfer": True}, topics=[5], initiators=[7],
        data_classes=["text"], bot=bot, now=NOW)
    assert link is not None, reason
    cid = await continuations.register_continuation(
        db1, chat_id=-1001, user_id=7,
        remaining_steps=[{"step_id": "send", "tool": "send_message",
                          "arguments": {"text": "after-restart"}}],
        link_id=link["link_id"], link_action="transfer",
        source_chat_id=-1001, target_chat_id=-1002, thread_id=5,
        data_class="text", now=NOW)
    assert await chat_links.revoke_link(
        db1, link["link_id"], actor_user_id=9, reason="stop", now=NOW + 1)
    await db1.close()
    db2 = DatabaseService(path)
    await db2.initialize()
    try:
        deps = await chat_links.list_link_dependents(db2, link["link_id"])
        assert deps and deps[0]["state"] == "cancelled"
        calls = []

        class Router:
            async def dispatch(self, name, arguments, context):
                calls.append(name)
                return json.dumps({"status": "success"})

        outcomes = await continuations.resume_for_target(
            db2, chat_id=-1001, user_id=7, router=Router(), bot=bot,
            continuation_id=cid,
            action_result={"status": "success", "ref": "x"}, now=NOW + 2)
        assert not calls
        assert all(item.get("continuation_id") != cid
                   or item.get("state") == "cancelled" for item in outcomes)
        router = ToolRouter(ToolDeps(None, None, db=db2))
        ctx = ToolContext(-1001, "передай", bot=bot, user_id=7)
        denied = json.loads(await router.dispatch("send_message", {
            "text": "no", "target_chat_id": -1002, "topic_id": 5}, ctx))
        assert denied["status"] == "error"
        assert denied["reason"] == "no_link"
    finally:
        await db2.close()


@pytest.mark.asyncio
async def test_chat_links_management_api_requires_both_admins_and_no_leak(
        link_db, monkeypatch):
    from aiogram.utils.web_app import WebAppUser
    from web.api import deps as web_deps
    from web.api.chat_links import chat_links_router
    from services.permissions import Permissions
    from services import web_runtime

    db = link_db
    bot = LinkBot()
    monkeypatch.setattr(web_runtime, "get_web_bot", lambda: bot)
    monkeypatch.setattr(lore_runtime, "get_lore_db", lambda: db)

    class Cache:
        pg_available = True
        def get_role(self, uid):
            return "admin"
        def roles(self):
            return {"admin": {"role_type": "global_admin"}}
        def get_permissions_by_telegram_id(self, uid):
            return Permissions.from_dict({"sections": ["*"],
                                          "actions": ["*"]})

    app = FastAPI()
    app.state.cache = Cache()
    app.include_router(chat_links_router, prefix="/api/access")

    async def _user():
        return WebAppUser(id=9, is_bot=False, first_name="Admin")

    app.dependency_overrides[web_deps.get_tma_user] = _user
    client = TestClient(app)
    hdr = {"X-Telegram-Init-Data": "test"}
    created = client.post("/api/access/chat_links", headers=hdr, json={
        "source_chat_id": -1001, "target_chat_id": -1002,
        "permissions": {"read": True, "transfer": True},
        "topics": [5], "initiators": [7], "data_classes": ["text"],
        "actions": ["read", "transfer"]})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["direction"] == "Чат -1001 → Чат -1002"
    assert "Чат -1001" in body["direction"] and "название" not in body
    listed = client.get("/api/access/chat_links", headers=hdr)
    assert listed.status_code == 200
    rows = listed.json()["links"]
    assert len(rows) == 1 and rows[0]["link_id"] == body["link_id"]
    assert rows[0]["dependent_tasks"] == []
    assert "независимые задачи" in rows[0]["consequences"]
    # Non-admin of both groups gets 403 and does not see the link.
    bot.admins.clear()
    class Cache2(Cache):
        def get_role(self, uid):
            return "user"
        def roles(self):
            return {"user": {"role_type": "user"}}
        def get_permissions_by_telegram_id(self, uid):
            return Permissions.from_dict({})
    app.state.cache = Cache2()
    async def _other():
        return WebAppUser(id=55, is_bot=False, first_name="Other")
    app.dependency_overrides[web_deps.get_tma_user] = _other
    denied = client.post("/api/access/chat_links", headers=hdr, json={
        "source_chat_id": -1001, "target_chat_id": -1002,
        "permissions": {"read": True}})
    assert denied.status_code == 403
    hidden = client.get("/api/access/chat_links", headers=hdr)
    assert hidden.status_code == 200 and hidden.json()["links"] == []
    # Revoke via admin.
    app.dependency_overrides[web_deps.get_tma_user] = _user
    app.state.cache = Cache()
    revoked = client.post(
        f"/api/access/chat_links/{body['link_id']}/revoke",
        headers=hdr, json={"reason": "test"})
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["active"] is False


@pytest.mark.asyncio
async def test_historical_inactive_unban_requires_active_obligation(link_db):
    db = link_db
    roster = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                 username="u5005", membership_status="left"),
    ), identity_complete=False)
    parsed = ParsedIntent(capability="unban", target_username="u5005",
                          target_fragment="U5005", target_mention="U5005")
    no_obligation = await moderation.resolve_explicit_target(
        parsed, roster=roster, chat_id=CHAT, db=db,
        text="Бот, разбань U5005", allow_absent=True, allow_banned=True)
    assert no_obligation.target_user_id is None
    assert no_obligation.target_resolution == "ambiguous"
    await db.db.execute(
        "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, "
        "scope_key, source_kind, state, trigger_json, steps_json, "
        "targets_json, created_at, updated_at, idempotency_key, indefinite) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("active-ban", BUYER, CHAT, f"chat:{CHAT}", "shop_order", "active",
         json.dumps({"kind": "event", "event": "moderation_target_join"}),
         json.dumps([{"action": "moderation"}]),
         json.dumps({"kind": moderation_deferred.KIND, "capability": "ban",
                     "target_user_id": 5005, "chat_id": CHAT,
                     "indefinite": True}),
         NOW, NOW, "active-ban", 1))
    await db.db.commit()
    with_obligation = await moderation.resolve_explicit_target(
        parsed, roster=roster, chat_id=CHAT, db=db,
        text="Бот, разбань U5005", allow_absent=True, allow_banned=True)
    assert with_obligation.target_user_id == 5005
    assert with_obligation.target_resolution == "resolved"


class _ScenarioSearch:
    def __init__(self, text):
        self.text = text
        self.calls = []

    async def search(self, query, max_symbols=None, **kwargs):
        self.calls.append(str(query))
        return self.text


class _ScenarioExtractor:
    def __init__(self, text):
        self.text = text
        self.calls = []

    async def extract_document(self, url, *, ceiling=None):
        from services.web_content_extractor import ExtractedDocument
        self.calls.append((str(url), ceiling))
        return ExtractedDocument(url=str(url), text=self.text,
                                 total_chars=len(self.text), ceiling=ceiling)


def _scenario_llm(base_cls, plan_builder, *, prompt_wrapper=None):
    class _LLM(base_cls):
        def __init__(self):
            super().__init__(l1=plan_builder(), l2="График отправлен.")
            self.decisions = []
            self.stage = 0

        async def generate(self, messages, **kwargs):
            step = str(kwargs.get("step") or "")
            if step == "orchestrator":
                content = "\n".join(
                    str(m.get("content") or "") for m in (messages or ()))
                def ok(tool):
                    return ("[%s | status=ok" % tool) in content
                def allowed(tool):
                    return ("- %s:" % tool) in content
                if not ok("execute_web_search") and allowed("execute_web_search"):
                    decision = {
                        "action": "call_tool", "tool": "execute_web_search",
                        "arguments": {"query": "verified release metrics"},
                        "reason": "find_source"}
                elif not ok("fetch_article"):
                    urls = re.findall(r"https?://[^\s\\\"'<>]+", content)
                    url = urls[0].rstrip(".,)") if urls else ""
                    decision = {
                        "action": "call_tool", "tool": "fetch_article",
                        "arguments": {"url": url}, "reason": "read_source"}
                elif not ok("render_chart"):
                    match = re.search(r"VALUE=([0-9]+(?:\.[0-9]+)?)", content)
                    year = re.search(r"YEAR=(\d{4})", content)
                    value = float(match.group(1)) if match else 0.0
                    x = year.group(1) if year else "2024"
                    url_match = re.search(r"SOURCE=(https?://[^\s\\\"'<>]+)",
                                          content)
                    source_url = (url_match.group(1) if url_match
                                  else "")
                    decision = {
                        "action": "call_tool", "tool": "render_chart",
                        "arguments": {
                            "chart_type": "line",
                            "title": "Verified metrics",
                            "unit": "%",
                            "series": [{
                                "label": "Indicator", "unit": "%",
                                "points": [{
                                    "x": x, "y": value,
                                    **({"source": source_url}
                                       if source_url else {})}]}],
                        },
                        "reason": "render_verified_data"}
                elif not ok("send_media"):
                    assets = re.findall(
                        r'\"asset_id\":\s*\"([^\"]+)\"', content)
                    decision = {
                        "action": "call_tool", "tool": "send_media",
                        "arguments": {
                            "media": assets[0] if assets else "",
                            "source": "artifact"},
                        "reason": "deliver_chart"}
                else:
                    decision = {"action": "finish",
                                "reason": "delivered"}
                self.decisions.append(decision)
                return json.dumps(decision, ensure_ascii=False)
            return await super().generate(messages, **kwargs)
    return _LLM


@pytest.mark.asyncio
async def test_real_user_path_search_fetch_chart_delivery_provenance(
        tmp_path):
    """Direct user turn -> controlled model plan -> real ToolRouter search/
    fetch/render_chart/send_media -> simulated Telegram delivery; changing the
    fetched source value changes the chart file and delivered bytes."""
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json
    from services import media_artifacts as ma

    doc_url = "https://data.example/report"
    search = _ScenarioSearch(
        "Official release metrics\nVerified values\n" + doc_url)
    extractor = _ScenarioExtractor(
        f"STATS REPORT\nSOURCE={doc_url}\nYEAR=2024\nVALUE=12.5")
    participants = (
        vs.VirtualParticipant(9001, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(30000, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )

    def _plan():
        return _plan_json(
            request_kind="ordinary",
            capabilities_needed=["web_search", "fetch_url",
                                 "render_chart", "send_media"],
            execution_mode="adaptive_tool_chain",
            search_intent="required", knowledge_origin="open_world")

    LLM = _scenario_llm(_FakeLLM, _plan)
    llm = LLM()
    sem = await vs.build_semantic_stack(
        tmp_path, participants=participants, llm=llm, price=0, seed=71,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        router = sem.direct.tool_router
        trace = []
        real_dispatch = router.dispatch

        async def _record(name, arguments, ctx):
            result = await real_dispatch(name, arguments, ctx)
            trace.append({"tool": name, "arguments": dict(arguments or {}),
                          "result": result})
            return result

        router.dispatch = _record
        await sem.send_text(
            BUYER, "Бот, проверь свежие значения показателя и пришли график",
            message_id=7101)
        tools_used = [row["tool"] for row in trace]
        assert "execute_web_search" in tools_used, tools_used
        assert "fetch_article" in tools_used, tools_used
        assert "render_chart" in tools_used, tools_used
        assert "send_media" in tools_used, tools_used
        assert search.calls and extractor.calls
        assert extractor.calls[0][0].rstrip("/") == doc_url.rstrip("/")
        chart_result = json.loads(next(
            row["result"] for row in trace if row["tool"] == "render_chart"))
        send_result = json.loads(next(
            row["result"] for row in trace
            if row["tool"] == "send_media"
            and row["arguments"].get("source") == "artifact"))
        fetch_result = json.loads(next(
            row["result"] for row in trace if row["tool"] == "fetch_article"))
        search_result = next(
            row["result"] for row in trace
            if row["tool"] == "execute_web_search")
        assert doc_url in search_result
        fetched_markdown = str(fetch_result.get("markdown") or "")
        assert "VALUE=12.5" in fetched_markdown
        assert chart_result["series"][0]["points"][0]["y"] == 12.5
        assert chart_result["series"][0]["points"][0]["source"] == doc_url
        assert len(sem.stack.session.media_sent) == 1
        sent_row = sem.stack.session.media_sent[0]
        assert sent_row["chat_id"] == int(sem.chat_id)
        # Provenance chain: dataset URL/value -> chart result artifact -> disk
        # file bytes -> sender confirmation/message id in simulated Telegram.
        asset_id = chart_result["artifact"]["asset_id"]
        artifact = ma.load_artifact(asset_id, chat_id=int(sem.chat_id))
        assert artifact is not None and artifact.stored
        disk = Path(artifact.path).read_bytes()
        assert disk.startswith(b"\x89PNG\r\n\x1a\n")
        assert hashlib.sha256(disk).hexdigest() == artifact.sha256
        assert sent_row["sha256"] == artifact.sha256
        assert sent_row["data"] == disk
        assert send_result["status"] == "success"
        assert int(send_result["message_id"]) == int(sent_row["message_id"])
        # Replace the source value/URL: the chart and delivered bytes change.
        doc_url2 = "https://data.example/report?v=2"
        search.text = ("Official release metrics\nVerified updated values\n"
                       + doc_url2)
        extractor.text = (
            f"STATS REPORT\nSOURCE={doc_url2}\nYEAR=2024\nVALUE=41.0")
        llm.l1_reply = _plan()
        llm.stage = 0
        await sem.send_text(
            BUYER, "Бот, проверь обновлённый показатель и пришли график",
            message_id=7102)
        assert len(sem.stack.session.media_sent) == 2
        second = sem.stack.session.media_sent[1]
        assert second["sha256"] != sent_row["sha256"]
        assert second["data"] != disk
        chart2 = json.loads([row for row in trace
                             if row["tool"] == "render_chart"][-1]["result"])
        assert chart2["series"][0]["points"][0]["y"] == 41.0
        assert chart2["series"][0]["points"][0]["source"] == doc_url2
        assert chart2["artifact"]["asset_id"] != asset_id
        # The same new capability serves another unrelated goal (bar chart
        # from user-supplied rows) without a new route or handler, and without
        # inventing web search/fetch when the user did not ask for research.
        before_data_only = len(trace)
        llm.l1_reply = _plan_json(
            request_kind="ordinary", capabilities_needed=["render_chart"],
            capability_arguments={"render_chart": {
                "chart_type": "bar", "title": "Counts", "unit": "items",
                "series": [{"label": "Counts", "points": [
                    {"x": "A", "y": 3}, {"x": "B", "y": 7}]}]}})
        await sem.send_text(BUYER, "Бот, пришли столбчатый график",
                            message_id=7103)
        bar_result = json.loads([row for row in trace
                                 if row["tool"] == "render_chart"][-1]["result"])
        assert bar_result["status"] == "ok", bar_result
        assert bar_result["chart_type"] == "bar"
        assert bar_result["series"][0]["points"][1]["y"] == 7
        assert all(row["tool"] not in ("execute_web_search", "fetch_article")
                   for row in trace[before_data_only:]), trace[before_data_only:]
        assert all(row["tool"] != "generate_image" for row in trace)
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_user_data_chart_with_configured_search_neither_searches_nor_blocks_research(
        tmp_path):
    """Owner C1-C2: a chart from the user's own data must not force web search.

    The external search capability is configured and ready (simulated key +
    controlled search provider), so the absence of a search call is real, not
    a capability-missing side effect.  Same stack: a research/verify turn with
    open-world origin still performs a real search.
    """
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json
    from services import hot_config, media_artifacts as ma

    class _ConfiguredSearchCache:
        def get(self, key, default=None):
            if key == "keys.tavily_api_key":
                return "simulated-test-key-not-real"
            return default

        def get_role(self, telegram_id):
            return None

        def roles(self):
            return {}

        def get_permissions(self, role_name):
            return None

        def get_permissions_by_telegram_id(self, telegram_id):
            return None

    participants = (
        vs.VirtualParticipant(9001, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(30000, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )

    user_data_plan = _plan_json(
        request_kind="ordinary",
        response_act="answer", structure="chat", tool_policy="auto",
        capabilities_needed=["render_chart", "send_media"],
        execution_mode="adaptive_tool_chain",
        knowledge_origin="conversation_only",
        search_intent="not_applicable")
    research_plan = _plan_json(
        request_kind="ordinary",
        response_act="research", structure="chat", tool_policy="auto",
        capabilities_needed=["web_search"],
        execution_mode="adaptive_tool_chain",
        knowledge_origin="open_world", search_intent="required")

    class _ChartAndResearchLLM(_FakeLLM):
        def __init__(self):
            super().__init__(l1=user_data_plan, l2="Готово.")
            self.mode = "user_data"
            self.decisions = []

        async def generate(self, messages, **kwargs):
            step = str(kwargs.get("step") or "")
            if step != "orchestrator":
                return await super().generate(messages, **kwargs)
            content = "\n".join(
                str(m.get("content") or "") for m in (messages or ()))

            def ok(tool):
                return ("[%s | status=ok" % tool) in content

            def allowed(tool):
                return ("- %s:" % tool) in content

            if self.mode == "user_data":
                if not ok("render_chart") and allowed("render_chart"):
                    decision = {
                        "action": "call_tool", "tool": "render_chart",
                        "arguments": {
                            "chart_type": "bar", "title": "Мои данные",
                            "series": [{"label": "Значения", "points": [
                                {"x": "A", "y": 3}, {"x": "B", "y": 7},
                                {"x": "C", "y": 5}]}],
                        },
                        "reason": "user_data_chart",
                    }
                elif not ok("send_media") and allowed("send_media"):
                    assets = re.findall(
                        r'"asset_id":\s*"([^"]+)"', content)
                    decision = {
                        "action": "call_tool", "tool": "send_media",
                        "arguments": {
                            "media": assets[0] if assets else "",
                            "source": "artifact"},
                        "reason": "deliver_chart",
                    }
                else:
                    decision = {"action": "finish",
                                "reason": "chart_delivered"}
            else:
                if not ok("execute_web_search") \
                        and allowed("execute_web_search"):
                    decision = {
                        "action": "call_tool", "tool": "execute_web_search",
                        "arguments": {"query": "ключевая ставка 2024"},
                        "reason": "verify_fresh_data",
                    }
                else:
                    decision = {"action": "finish",
                                "reason": "verified"}
            self.decisions.append(decision)
            return json.dumps(decision, ensure_ascii=False)

    search = _ScenarioSearch("Ключевая ставка 2024: 16%")
    extractor = _ScenarioExtractor("не используется")
    llm = _ChartAndResearchLLM()
    previous_cache = hot_config.get_config_cache()
    hot_config.set_config_cache(_ConfiguredSearchCache())
    sem = await vs.build_semantic_stack(
        tmp_path, participants=participants, llm=llm, price=0, seed=91,
        enable_tool_router=True, tool_search=search)
    try:
        sem.direct.tool_router.deps.extractor = extractor
        router = sem.direct.tool_router
        trace = []
        real_dispatch = router.dispatch

        async def _record(name, arguments, ctx):
            result = await real_dispatch(name, arguments, ctx)
            trace.append({"tool": name, "arguments": dict(arguments or {}),
                          "result": result})
            return result

        router.dispatch = _record
        await sem.send_text(
            BUYER,
            "Бот, построй столбчатый график по моим данным: "
            "A — 3, B — 7, C — 5.",
            message_id=7201)
        user_tools = [row["tool"] for row in trace]
        assert "execute_web_search" not in user_tools, user_tools
        assert "fetch_article" not in user_tools, user_tools
        assert search.calls == [] and extractor.calls == []
        chart_row = next(row for row in trace if row["tool"] == "render_chart")
        chart = json.loads(chart_row["result"])
        assert chart["status"] == "ok", chart
        assert chart["chart_type"] == "bar"
        assert [p["y"] for p in chart["series"][0]["points"]] == [3.0, 7.0, 5.0]
        assert "send_media" in user_tools, user_tools
        assert len(sem.stack.session.media_sent) == 1
        sent_row = sem.stack.session.media_sent[0]
        assert sent_row["chat_id"] == int(sem.chat_id)
        asset_id = chart["artifact"]["asset_id"]
        artifact = ma.load_artifact(asset_id, chat_id=int(sem.chat_id))
        assert artifact is not None and artifact.stored
        disk = Path(artifact.path).read_bytes()
        assert disk.startswith(b"\x89PNG\r\n\x1a\n")
        assert hashlib.sha256(disk).hexdigest() == artifact.sha256
        assert sent_row["sha256"] == artifact.sha256
        assert sent_row["data"] == disk
        # Same configured search stack: a verify/research turn still searches.
        before_research = len(trace)
        llm.mode = "research"
        llm.l1_reply = research_plan
        await sem.send_text(
            BUYER, "Бот, проверь свежие данные про ключевую ставку 2024",
            message_id=7202)
        research_tools = [row["tool"] for row in trace[before_research:]]
        assert "execute_web_search" in research_tools, research_tools
        assert search.calls, "research/verify turn did not call search"
    finally:
        await sem.close()
        hot_config.set_config_cache(previous_cache)


@pytest.mark.asyncio
async def test_linked_chat_real_direct_user_path_and_revoke_flow(tmp_path):
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json
    target_chat = -100777002
    participants = (
        vs.VirtualParticipant(9001, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(30000, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )
    plan_read = _plan_json(
        request_kind="ordinary", capabilities_needed=["linked_chat"],
        capability_arguments={"linked_chat": {
            "operation": "read_recent", "target_chat_id": target_chat,
            "topic_id": 5, "data_class": "text"}})
    plan_send = _plan_json(
        request_kind="ordinary", capabilities_needed=["send_message"],
        capability_arguments={"send_message": {
            "text": "Итог из связанного чата", "target_chat_id": target_chat,
            "topic_id": 5}})
    llm = _FakeLLM(l1=plan_read, l2="Готово.")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=participants, llm=llm, price=0, seed=77,
        enable_tool_router=True)
    try:
        await sem.stack.db.db.execute(
            "INSERT INTO smart_messages (chat_id, tg_message_id, text, "
            "timestamp, media_type, thread_id) VALUES (?,?,?,?,?,?)",
            (target_chat, 701, "разрешённый факт из связанной группы", NOW,
             "text", 5))
        await sem.stack.db.db.execute(
            "INSERT INTO smart_messages (chat_id, tg_message_id, text, "
            "timestamp, media_type, thread_id) VALUES (?,?,?,?,?,?)",
            (target_chat, 702, "закрытая тема не утекает", NOW, "text", 6))
        await sem.stack.db.db.commit()
        owner_id = int(sem.stack.session.owner_id or 9001)
        link, reason = await chat_links.create_link(
            sem.stack.db, actor_user_id=owner_id,
            source_chat_id=int(sem.chat_id), target_chat_id=target_chat,
            permissions={"read": True, "analyze": True, "transfer": True,
                         "publish_result": True},
            topics=[5], data_classes=["text"], bot=sem.stack.bot,
            now=NOW)
        assert link is not None, reason
        # Real user-message ingress through Dispatcher -> DirectChatService ->
        # L1 controlled plan -> deterministic tool execution -> real ToolRouter
        # -> linked_chat handler -> evidence passed to the real L2 writer.
        await sem.send_text(BUYER, "Бот, прочитай связанную группу",
                            message_id=6101)
        l2_text = "\n".join(
            str(m.get("content") or "")
            for m in llm.last_messages("l2_writer"))
        assert "разрешённый факт из связанной группы" in l2_text
        assert "закрытая тема не утекает" not in l2_text
        # Adjacent transfer (send_message with target) goes only to target.
        llm.l1_reply = plan_send
        sent_before = [dict(item) for item in sem.stack.session.messages]
        await sem.send_text(BUYER, "Бот, передай итог в связанную группу",
                            message_id=6102)
        target_msgs = [item for item in sem.stack.session.messages
                       if int(item.get("chat_id") or 0) == int(target_chat)
                       and "Итог из связанного чата" in str(
                           item.get("text") or "")]
        assert len(target_msgs) == 1
        assert not any(
            "Итог из связанного чата" in str(item.get("text") or "")
            and int(item.get("chat_id") or 0) == int(sem.chat_id)
            for item in sem.stack.session.messages
            if item not in sent_before)
        # Revoke: same natural request no longer reaches the target chat.
        assert await chat_links.revoke_link(
            sem.stack.db, link["link_id"], actor_user_id=owner_id,
            reason="test_revoke", now=NOW + 10)
        await sem.send_text(BUYER, "Бот, передай итог в связанную группу",
                            message_id=6103)
        target_after = [item for item in sem.stack.session.messages
                        if int(item.get("chat_id") or 0) == int(target_chat)
                        and "Итог из связанного чата" in str(
                            item.get("text") or "")]
        assert len(target_after) == 1
    finally:
        await sem.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("complete", [True, False])
async def test_historical_unban_active_obligation_gate_independent_of_roster(
        tmp_path, complete):
    import time as _time
    path = str(tmp_path / ("b2-p%d.sqlite" % int(complete)))
    db = DatabaseService(path)
    await db.initialize()

    def _roster():
        return addrs.AddresseeRoster((
            addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                     username="u5005",
                                     membership_status="left"),
        ), identity_complete=complete)

    parsed_unban = ParsedIntent(
        capability="unban", target_username="u5005",
        target_fragment="U5005", target_mention="U5005")
    parsed_mute = ParsedIntent(
        capability="mute", duration_seconds=3600,
        target_username="u5005", target_fragment="U5005",
        target_mention="U5005")

    async def _resolve(roster=None, *, parsed=parsed_unban, db_obj=None,
                       text="Бот, разбань U5005"):
        return await moderation.resolve_explicit_target(
            parsed, roster=roster or _roster(), chat_id=CHAT,
            db=db if db_obj is None else db_obj,
            text=text, allow_absent=True, allow_banned=True)

    async def _add(did, *, capability="ban", chat=CHAT, user=5005,
                   state="active", expires_at=None):
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, BUYER, chat, f"chat:{chat}", "shop_order", state,
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": capability, "target_user_id": user,
                         "chat_id": chat, "indefinite": True}),
             NOW, NOW, did, 1, expires_at))
        await db.db.commit()

    try:
        # Independent probe case: complete roster + left + no obligation (with
        # and without a DB) must not resolve.
        for db_obj in (db, None):
            out = await _resolve(db_obj=db_obj)
            assert out.target_user_id is None, (complete, db_obj, out)
            assert out.target_resolution == "ambiguous"
            assert out.target_candidates

        # A complete roster still resolves an exact current member; incomplete
        # roster continues to ask for confirmation.
        present = addrs.AddresseeRoster((
            addrs.AddresseeCandidate(ref="p1", user_id=5006, name="U5006",
                                     username="u5006",
                                     membership_status="member"),
        ), identity_complete=complete)
        present_parsed = ParsedIntent(
            capability="mute", duration_seconds=3600,
            target_username="u5006", target_fragment="U5006",
            target_mention="U5006")
        present_out = await _resolve(
            present, parsed=present_parsed, text="Бот, замуть U5006")
        if complete:
            assert present_out.target_user_id == 5006
            assert present_out.target_resolution == "resolved"
        else:
            assert present_out.target_user_id is None
            assert present_out.target_resolution == "ambiguous"

        # Wrong capability/action, different chat, expired and non-active
        # obligations all fail the exact active-obligation gate.
        await _add("mute-cap", capability="mute")
        await _add("unban-cap", capability="unban")
        await _add("other-chat", chat=-1009)
        await _add("expired", expires_at=int(_time.time()) - 1)
        await _add("stopped", state="stopped")
        await _add("paused", state="paused")
        await _add("completed", state="completed")
        for label in ("mute-cap", "unban-cap", "other-chat", "expired",
                      "stopped", "paused", "completed"):
            out = await _resolve()
            assert out.target_user_id is None, (complete, label, out)
            assert out.target_resolution == "ambiguous", (complete, label, out)

        # Wrong target ID cannot borrow another ID's active ban.
        await _add("other-user", user=5007)
        assert (await _resolve()).target_user_id is None
        # Wrong member status (banned) without an obligation also asks.
        banned = addrs.AddresseeRoster((
            addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                     username="u5005",
                                     membership_status="banned"),
        ), identity_complete=complete)
        assert (await _resolve(banned)).target_user_id is None

        # Exact active, non-expired obligation (matching ID/chat/action) passes
        # for both complete and incomplete rosters.
        await _add("active-ban", expires_at=int(_time.time()) + 3600)
        positive = await _resolve()
        assert positive.target_user_id == 5005
        assert positive.target_resolution == "resolved"
        same = await _resolve(banned)
        assert same.target_user_id == 5005
        assert same.target_resolution == "resolved"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_current_member_incomplete_roster_never_uses_obligation_bypass(
        tmp_path):
    import time as _time
    db = DatabaseService(str(tmp_path / "b2-current-member.sqlite"))
    await db.initialize()

    def _roster(complete, status="member"):
        return addrs.AddresseeRoster((
            addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                     username="u5005",
                                     membership_status=status),
        ), identity_complete=complete)

    async def _resolve(complete, capability="unban", status="member"):
        parsed = ParsedIntent(
            capability=capability, target_username="u5005",
            target_fragment="U5005", target_mention="U5005")
        return await moderation.resolve_explicit_target(
            parsed, roster=_roster(complete, status), chat_id=CHAT, db=db,
            text="Бот, разбань U5005", allow_absent=True, allow_banned=True)

    async def _add(did, *, capability="ban", chat=CHAT, user=5005,
                   state="active", expires_at=None):
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, BUYER, chat, f"chat:{chat}", "shop_order", state,
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": capability, "target_user_id": user,
                         "chat_id": chat, "indefinite": True}),
             NOW, NOW, did, 1, expires_at))
        await db.db.commit()

    try:
        # No obligation: incomplete current member asks, complete resolves.
        assert (await _resolve(False)).target_user_id is None
        assert (await _resolve(True)).target_user_id == 5005

        # Exact active ban must not bypass incomplete-roster confirmation for
        # a current member, while the complete roster still resolves.
        await _add("active-ban")
        for complete, expected_resolution in ((False, "ambiguous"),
                                              (True, "resolved")):
            out = await _resolve(complete)
            assert out.target_resolution == expected_resolution, out
            assert out.target_user_id == (5005 if complete else None)

        # Active mute + unmute has the same rule.
        await _add("active-mute", capability="mute")
        for complete, expected_resolution in ((False, "ambiguous"),
                                              (True, "resolved")):
            out = await _resolve(complete, capability="unmute")
            assert out.target_resolution == expected_resolution, out
            assert out.target_user_id == (5005 if complete else None)

        # Wrong capability, wrong chat, expired and inactive obligations cannot
        # make an incomplete current member resolve either.
        await db.db.execute("DELETE FROM action_directives")
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("wrong-cap", BUYER, CHAT, f"chat:{CHAT}", "shop_order",
             "active",
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": "mute", "target_user_id": 5005,
                         "chat_id": CHAT, "indefinite": True}),
             NOW, NOW, "wrong-cap", 1, None))
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("other-chat", BUYER, CHAT, f"chat:{CHAT}", "shop_order",
             "active",
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": "ban", "target_user_id": 5005,
                         "chat_id": -1009, "indefinite": True}),
             NOW, NOW, "other-chat", 1, None))
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("expired", BUYER, CHAT, f"chat:{CHAT}", "shop_order", "active",
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": "ban", "target_user_id": 5005,
                         "chat_id": CHAT, "indefinite": True}),
             NOW, NOW, "expired", 1, int(_time.time()) - 1))
        await db.db.commit()
        assert (await _resolve(False)).target_resolution == "ambiguous"
        assert (await _resolve(False, capability="unmute")).target_resolution \
            == "ambiguous"
        # Complete current member still resolves even with these stale/wrong
        # obligations present.
        assert (await _resolve(True)).target_user_id == 5005
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_historical_unban_active_obligation_controls_negative_cases(link_db):
    db = link_db
    roster = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                 username="u5005", membership_status="left"),
    ), identity_complete=False)
    parsed = ParsedIntent(capability="unban", target_username="u5005",
                          target_fragment="U5005", target_mention="U5005")

    async def _add_dir(did, *, capability="ban", chat=CHAT, user=5005,
                       state="active", expires_at=None):
        await db.db.execute(
            "INSERT INTO action_directives (directive_id, owner_user_id, "
            "chat_id, scope_key, source_kind, state, trigger_json, steps_json, "
            "targets_json, created_at, updated_at, idempotency_key, indefinite, "
            "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, BUYER, chat, f"chat:{chat}", "shop_order", state,
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]),
             json.dumps({"kind": moderation_deferred.KIND,
                         "capability": capability, "target_user_id": user,
                         "chat_id": chat, "indefinite": True}),
             NOW, NOW, did, 1, expires_at))
        await db.db.commit()

    async def _resolve():
        return await moderation.resolve_explicit_target(
            parsed, roster=roster, chat_id=CHAT, db=db,
            text="Бот, разбань U5005", allow_absent=True, allow_banned=True)

    # Wrong capability, wrong chat, expired and cancelled obligations do not
    # turn a historical name into a current identity.
    await _add_dir("mute-only", capability="mute")
    assert (await _resolve()).target_user_id is None
    await _add_dir("other-chat", chat=-1009)
    assert (await _resolve()).target_user_id is None
    await _add_dir("expired", expires_at=NOW - 1)
    assert (await _resolve()).target_user_id is None
    await _add_dir("inactive", state="completed")
    assert (await _resolve()).target_user_id is None
    # Two historical identities with one active obligation remain ambiguous:
    # an active ban cannot choose between names, only confirm the one exact ID.
    two = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(ref="p1", user_id=5005, name="U5005",
                                 username="u5005", membership_status="left"),
        addrs.AddresseeCandidate(ref="p2", user_id=5006, name="U5005",
                                 username="u5006", membership_status="left"),
    ), identity_complete=False)
    await _add_dir("exact-ban")
    with_two = await moderation.resolve_explicit_target(
        parsed, roster=two, chat_id=CHAT, db=db,
        text="Бот, разбань U5005", allow_absent=True, allow_banned=True)
    assert with_two.target_user_id is None
    assert with_two.target_resolution == "ambiguous"
    exact = await _resolve()
    assert exact.target_user_id == 5005
    assert exact.target_resolution == "resolved"


@pytest_asyncio.fixture()
async def membership_stack(tmp_path):
    path = str(tmp_path / "membership-ingress.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    from services.shop_store import SQLiteShopStore
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path)
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db, now_fn=lambda: NOW)
    yield SimpleNamespace(db=db, store=store, vote_store=vote_store,
                          bot=bot, lifecycle=lifecycle)
    vote_store.close()
    store.close()
    await db.close()


@pytest.mark.asyncio
async def test_event_ingress_recovers_chat_member_and_join_effects_once(
        membership_stack):
    from services import participant_directory
    from services import effect_authority
    from services import moderation_interaction as interaction
    stack = membership_stack
    stack.bot.seed_member(status="left")
    for cap in ("mute", "media_restrict"):
        grant = await grants.issue_grant(
            stack.db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
            chat_id=CHAT, capabilities=("shop_moderation_action",),
            scope={"params": {"capability": cap}},
            source_kind=grants.SOURCE_SYSTEM, ttl_seconds=800 * 86400,
            now=NOW)
        authority = effect_authority.AuthorityContext(
            obligation_id=f"ob-{cap}", grant_id=grant.grant.grant_id,
            grant_generation=grant.grant.generation,
            scope_key=grants.scope_key_for(CHAT),
            capability="shop_moderation_action",
            target={"capability": cap, "target_user_id": TARGET,
                    "chat_id": CHAT},
            operation_key=f"op-{cap}", actor_user_id=BUYER, basis="system")
        created, reason = await moderation_deferred.create_deferred_directive(
            stack.db, authority=authority, order_id=f"o-{cap}",
            vote_id=f"v-{cap}", chat_id=CHAT, owner_user_id=BUYER,
            execution_intent={"capability": cap, "target_user_id": TARGET,
                              "indefinite": True},
            until_ts=None, reason="target_absent", now=NOW,
            idempotency_key=f"ing-{cap}")
        assert created, reason
    event_ingress.configure(db=stack.db, bot=stack.bot)
    try:
        old = SimpleNamespace(user=SimpleNamespace(id=TARGET, is_bot=False),
                              status="left")
        new = SimpleNamespace(user=SimpleNamespace(
            id=TARGET, is_bot=False, username=f"u{TARGET}",
            first_name="U"), status="member")
        upd = SimpleNamespace(
            update_id=9911, event_type="chat_member", message=None,
            chat_member=SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                date=SimpleNamespace(timestamp=lambda: NOW),
                old_chat_member=old, new_chat_member=new,
                from_user=SimpleNamespace(id=TARGET)),
            chat_join_request=None)
        assert await event_ingress.register_update(stack.db, upd, now=NOW)
        assert await event_ingress.pending_count(stack.db) == 1
        # Simulate a process crash: registration already committed, drain
        # happens after restart.  The drain must persist membership and
        # trigger the canonical deferred/join path for both obligations once.
        processed = await event_ingress.drain_pending(stack.db, now=NOW)
        assert processed == 1
        assert await event_ingress.pending_count(stack.db) == 0
        row = await stack.db.get_tg_membership(CHAT, TARGET)
        assert row is not None
        membership = dict(row)
        assert membership.get("status") == "member"
        cur = await stack.db.db.execute(
            "SELECT COUNT(*) FROM action_directive_events")
        count = int((await cur.fetchone())[0])
        assert count == 2
        # Replay of the same durable update does not create duplicates.
        await event_ingress.register_update(stack.db, upd, now=NOW)
        assert await event_ingress.drain_pending(stack.db, now=NOW) == 0
        cur = await stack.db.db.execute(
            "SELECT COUNT(*) FROM action_directive_events")
        assert int((await cur.fetchone())[0]) == 2
        # Duplicate presence source with the same timestamp key also dedups.
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=CHAT, user_id=TARGET,
            event_key=f"join:{CHAT}:{TARGET}:{NOW}", now=NOW + 1)
        cur = await stack.db.db.execute(
            "SELECT COUNT(*) FROM action_directive_events")
        assert int((await cur.fetchone())[0]) == 2
    finally:
        event_ingress._RUNTIME["configured"] = False
        event_ingress._RUNTIME["bot"] = None


@pytest.mark.asyncio
async def test_event_ingress_membership_failure_stays_pending_and_recovers(
        membership_stack, monkeypatch):
    stack = membership_stack
    stack.bot.seed_member(status="left")
    upd = SimpleNamespace(
        update_id=9922, event_type="chat_member", message=None,
        chat_member=SimpleNamespace(
            chat=SimpleNamespace(id=CHAT),
            date=SimpleNamespace(timestamp=lambda: NOW),
            old_chat_member=SimpleNamespace(
                user=SimpleNamespace(id=TARGET, is_bot=False), status="left"),
            new_chat_member=SimpleNamespace(
                user=SimpleNamespace(id=TARGET, is_bot=False,
                                     username=f"u{TARGET}", first_name="U"),
                status="member"),
            from_user=SimpleNamespace(id=TARGET)),
        chat_join_request=None)
    event_ingress.configure(db=stack.db, bot=stack.bot)
    try:
        assert await event_ingress.register_update(stack.db, upd, now=NOW)
        original = stack.db.upsert_tg_membership

        async def _boom(*args, **kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr(stack.db, "upsert_tg_membership", _boom)
        assert await event_ingress.drain_pending(stack.db, now=NOW) == 0
        assert await event_ingress.pending_count(stack.db) == 1
        cur = await stack.db.db.execute(
            "SELECT attempts, last_error FROM telegram_event_ingress "
            "WHERE update_id=9922")
        row = await cur.fetchone()
        assert int(row["attempts"]) == 1
        assert row["last_error"]
        assert await stack.db.get_tg_membership(CHAT, TARGET) is None
        # Process "restart": restore storage, drain again; effect applied once
        # and row becomes processed without a duplicate presence event.
        monkeypatch.setattr(stack.db, "upsert_tg_membership", original)
        assert await event_ingress.drain_pending(stack.db, now=NOW) == 1
        assert await event_ingress.pending_count(stack.db) == 0
        mem = await stack.db.get_tg_membership(CHAT, TARGET)
        assert mem is not None and mem["status"] == "member"
    finally:
        event_ingress._RUNTIME["configured"] = False
        event_ingress._RUNTIME["bot"] = None


@pytest.mark.asyncio
async def test_event_ingress_join_request_and_service_join_effects(
        membership_stack):
    from services import effect_authority
    stack = membership_stack
    stack.bot.seed_member(status="left")
    grant = await grants.issue_grant(
        stack.db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
        chat_id=CHAT, capabilities=("shop_moderation_action",),
        scope={"params": {"capability": "ban"}},
        source_kind=grants.SOURCE_SYSTEM, ttl_seconds=800 * 86400, now=NOW)
    authority = effect_authority.AuthorityContext(
        obligation_id="ob-jreq", grant_id=grant.grant.grant_id,
        grant_generation=grant.grant.generation,
        scope_key=grants.scope_key_for(CHAT),
        capability="shop_moderation_action",
        target={"capability": "ban", "target_user_id": TARGET,
                "chat_id": CHAT},
        operation_key="op-jreq", actor_user_id=BUYER, basis="system")
    created, reason = await moderation_deferred.create_deferred_directive(
        stack.db, authority=authority, order_id="o-jreq",
        vote_id="v-jreq", chat_id=CHAT, owner_user_id=BUYER,
        execution_intent={"capability": "ban", "target_user_id": TARGET,
                          "indefinite": True},
        until_ts=None, reason="target_absent", now=NOW,
        idempotency_key="ing-jreq")
    assert created, reason
    event_ingress.configure(db=stack.db, bot=stack.bot)
    try:
        jreq = SimpleNamespace(
            update_id=9933, event_type="chat_join_request", message=None,
            chat_member=None,
            chat_join_request=SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                from_user=SimpleNamespace(id=TARGET, is_bot=False,
                                          username=f"u{TARGET}",
                                          first_name="U"),
                date=SimpleNamespace(timestamp=lambda: NOW)))
        assert await event_ingress.register_update(stack.db, jreq, now=NOW)
        assert await event_ingress.drain_pending(stack.db, now=NOW) == 1
        identity = await stack.db.get_tg_identity(TARGET)
        assert identity is not None
        cur = await stack.db.db.execute(
            "SELECT event_key FROM action_directive_events")
        keys = [str(r["event_key"]) for r in await cur.fetchall()]
        assert f"joinreq:{CHAT}:{TARGET}:{NOW}" in keys
        # Service new_chat_members for a second target without obligation
        # persists membership and triggers join with the live-handler key.
        other = 9101
        stack.bot.seed_member(other, status="left")
        msg = SimpleNamespace(
            update_id=9944, event_type="message", chat_member=None,
            chat_join_request=None,
            message=SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                from_user=SimpleNamespace(id=other, is_bot=False),
                message_id=8801,
                date=SimpleNamespace(timestamp=lambda: NOW + 5),
                message_thread_id=None,
                text="",
                new_chat_members=[SimpleNamespace(
                    id=other, is_bot=False, username="u9101",
                    first_name="New")],
                left_chat_member=None,
                reply_to_message=None))
        assert await event_ingress.register_update(stack.db, msg,
                                                   now=NOW + 5)
        assert await event_ingress.drain_pending(stack.db, now=NOW + 5) == 1
        mem = await stack.db.get_tg_membership(CHAT, other)
        assert mem is not None and mem["status"] == "member"
        # Same fact replayed as chat_member with the same timestamp key does
        # not create a duplicate presence event.
        before = await stack.db.db.execute(
            "SELECT COUNT(*) FROM action_directive_events")
        before_count = int((await before.fetchone())[0])
        upd = SimpleNamespace(
            update_id=9955, event_type="chat_member", message=None,
            chat_join_request=None,
            chat_member=SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                date=SimpleNamespace(timestamp=lambda: NOW + 5),
                old_chat_member=SimpleNamespace(
                    user=SimpleNamespace(id=other, is_bot=False),
                    status="left"),
                new_chat_member=SimpleNamespace(
                    user=SimpleNamespace(id=other, is_bot=False,
                                         username="u9101", first_name="New"),
                    status="member"),
                from_user=SimpleNamespace(id=other)))
        assert await event_ingress.register_update(stack.db, upd, now=NOW + 5)
        assert await event_ingress.drain_pending(stack.db, now=NOW + 5) == 1
        after = await stack.db.db.execute(
            "SELECT COUNT(*) FROM action_directive_events")
        assert int((await after.fetchone())[0]) == before_count
    finally:
        event_ingress._RUNTIME["configured"] = False
        event_ingress._RUNTIME["bot"] = None


@pytest.mark.asyncio
async def test_render_chart_send_media_explicit_data_provenance(
        tmp_path, monkeypatch):
    """Explicit user-supplied rows -> render_chart -> send_media provenance.

    This covers the renderer, artifact persistence and delivery of already
    supplied data; it does NOT exercise search or article extraction. The
    natural research path (search -> fetch_article -> extracted value ->
    chart -> send) is covered by
    ``test_real_user_path_search_fetch_chart_delivery_provenance``.
    """
    from services import media_artifacts as ma
    from tests.test_shop_universal_media_events_01 import _virtual_bot

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    db = DatabaseService(str(tmp_path / "combo-real.db"))
    await db.initialize()
    try:
        bot, session = _virtual_bot()
        router = ToolRouter(ToolDeps(None, None, db=db))
        ctx = ToolContext(CHAT, "найди числа и построй график", bot=bot,
                          user_id=BUYER)
        # Real capability dispatch (ToolRouter -> capability_catalog handler,
        # policy/scope included) for both steps of a novel goal.
        chart = json.loads(await router.dispatch("render_chart", {
            "chart_type": "line", "title": "Verified rows",
            "unit": "%",
            "series": [{"label": "Indicator", "unit": "%", "points": [
                {"x": "2024", "y": 12.5, "source": "https://example.test/a"},
                {"x": "2025", "y": 28.0,
                 "source": "https://example.test/a"}]}]}, ctx))
        assert chart["status"] == "ok", chart
        assert chart["series"][0]["points"][1]["y"] == 28.0
        assert chart["series"][0]["points"][1]["source"] == "https://example.test/a"
        sent = json.loads(await router.dispatch(
            "send_media", {"media": chart["artifact_ref"]}, ctx))
        assert sent["status"] == "success", sent
        assert len(session.media_sent) == 1
        assert session.media_sent[0]["data"] == open(
            ma.load_artifact(chart["artifact"]["asset_id"], chat_id=CHAT).path,
            "rb").read()
        # Replacing a source value produces a different artifact/file; no
        # paid image_generation call and no duplicate send.
        chart2 = json.loads(await router.dispatch("render_chart", {
            "chart_type": "line", "title": "Verified rows", "unit": "%",
            "series": [{"label": "Indicator", "unit": "%", "points": [
                {"x": "2024", "y": 12.5, "source": "https://example.test/a"},
                {"x": "2025", "y": 41.0,
                 "source": "https://example.test/a"}]}]}, ctx))
        assert chart2["artifact"]["asset_id"] != chart["artifact"]["asset_id"]
        assert chart2["artifact"]["sha256"] != chart["artifact"]["sha256"]
        assert len(session.media_sent) == 1
    finally:
        await db.close()
