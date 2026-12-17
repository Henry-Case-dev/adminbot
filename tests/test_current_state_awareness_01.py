"""CURRENT-STATE-AWARENESS-01 — controlled-data tests.

Covers owner source §§5-11/§14-§15 for the implemented read/context/tool
vertical slice:

* deterministic remaining time / end facts (finite, indefinite, unknown);
* active vs expired vs early-removed vs overridden vs indefinite journal
  effects, stacking, restart (durable journal is the only source);
* manual admin vs internal record (actual Telegram state is authoritative,
  mismatch is explicit);
* active/periodic/indefinite obligations and a purchased temporary personality;
* finished history;
* unknown/unavailable source is never reported as "none";
* arbitrary natural query selects the read path via the existing L1 capability
  mapping (not a phrase table), and the read is non-mutating (no buy/apply);
* privacy: a model-supplied chat id cannot redirect the read to another chat.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import aiosqlite
import pytest

from services import current_state as cs
from services import managed_directives as md
from services import obligation_effects as effects
from services import shop_votes
from services import direct_execution as dx
from services import direct_l1 as l1
from services import tool_loop
from services.tool_router import ToolContext, ToolDeps, ToolRouter


CHAT = -1007770003
NOW = 1_800_000_000


class _Db:
    """Minimal DatabaseService-shaped wrapper over one aiosqlite connection."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.db = conn


async def _memory_db() -> tuple[_Db, aiosqlite.Connection]:
    conn = await aiosqlite.connect(":memory:")
    conn.row_factory = aiosqlite.Row
    return _Db(conn), conn


async def _journal(db: _Db) -> None:
    await effects.ensure_journal_schema(db.db)


async def _add_effect(conn, *, key: str, capability: str, user_id: int,
                      until: int | None, state: str = "applied",
                      indefinite: bool = False, observed: int | None = None) -> None:
    moment = observed or NOW
    await effects.record_pending(
        conn, effect_key=key, obligation_id="ob1_" + "a" * 32,
        logical_run_key="run-" + key, effect_kind=capability,
        resource_key="moderation:%d:%d:%s" % (CHAT, user_id, capability),
        desired={"capability": capability, "target_user_id": user_id,
                 "indefinite": indefinite},
        expected_until=until, now=moment)
    if state == "applied":
        await effects.mark_applied(conn, key, applied_at=moment,
                                   expected_until=until, now=moment)
    elif state == "unknown":
        await effects.mark_unknown(conn, key, now=moment)
    elif state == "reverted":
        await effects.mark_reverted(conn, key, now=moment)
    elif state == "superseded":
        await effects.mark_superseded(conn, key, now=moment)


# ── deterministic time ─────────────────────────────────────────────────────


def test_remaining_time_is_deterministic():
    assert cs.remaining_seconds(NOW + 3600, NOW) == 3600
    assert cs.remaining_seconds(NOW - 1, NOW) == 0
    assert cs.remaining_seconds(None, NOW) is None
    assert cs.format_duration(3900) == "1 ч 5 мин"
    assert cs.format_duration(90) == "1 мин"


def test_end_fact_finite_indefinite_unknown():
    finite = cs.end_fact(NOW + 3600, indefinite=False, now=NOW)
    assert finite["expires_at"] == NOW + 3600
    assert finite["remaining_seconds"] == 3600
    assert finite["end_label"].startswith("до ")
    indefinite = cs.end_fact(None, indefinite=True, now=NOW)
    assert indefinite["end_label"] == "бессрочно"
    assert indefinite["remaining_seconds"] is None
    unknown = cs.end_fact(None, indefinite=False, now=NOW)
    # A missing end for a finite term is unknown, never "forever".
    assert unknown.get("unknown_end") is True
    assert unknown["end_label"] == ""


# ── active effects: expired/early-removed/overridden/indefinite/stacked ────


@pytest.mark.asyncio
async def test_active_effects_only_and_exact_end():
    db, conn = await _memory_db()
    await _journal(db)
    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await _add_effect(conn, key="mute:43", capability="mute", user_id=43,
                      until=NOW - 10)                       # expired
    await _add_effect(conn, key="mute:44", capability="mute", user_id=44,
                      until=NOW + 3600, state="reverted")   # early removal
    await _add_effect(conn, key="ban:45", capability="ban", user_id=45,
                      until=None, indefinite=True)          # indefinite
    await _add_effect(conn, key="unknown:46", capability="mute", user_id=46,
                      until=NOW + 600, state="unknown")
    await conn.commit()

    active, src = await cs.read_active_effects(db, chat_id=CHAT, now=NOW)
    assert src == cs.SOURCE_OK
    by_target = {item.target_user_id: item for item in active}
    assert set(by_target) == {42, 45, 46}
    assert by_target[42].end["remaining_seconds"] == 3600
    assert by_target[45].end["indefinite"] is True
    assert by_target[45].end["remaining_seconds"] is None
    assert by_target[46].state == "unknown"


@pytest.mark.asyncio
async def test_override_and_stacking_resolve_to_latest_active():
    db, conn = await _memory_db()
    await _journal(db)
    # mute then ban overrides the mute resource
    await _add_effect(conn, key="mute:50", capability="mute", user_id=50,
                      until=NOW + 3600, observed=NOW)
    await effects.mark_superseded(conn, "mute:50", reason="ban")
    await _add_effect(conn, key="ban:50", capability="ban", user_id=50,
                      until=NOW + 7200, observed=NOW + 5)
    # stacked mute: two contributions, later one is the effective end
    await _add_effect(conn, key="mute:51:a", capability="mute", user_id=51,
                      until=NOW + 600, observed=NOW)
    await _add_effect(conn, key="mute:51:b", capability="mute", user_id=51,
                      until=NOW + 1800, observed=NOW + 1)
    await conn.commit()

    active, _ = await cs.read_active_effects(db, chat_id=CHAT, now=NOW)
    by_target = {item.target_user_id: item for item in active}
    assert 50 in by_target and by_target[50].capability == "ban"
    assert by_target[50].end["remaining_seconds"] == 7200
    assert by_target[51].end["remaining_seconds"] == 1800


@pytest.mark.asyncio
async def test_restart_reads_durable_journal():
    db, conn = await _memory_db()
    await _journal(db)
    await _add_effect(conn, key="mute:60", capability="mute", user_id=60,
                      until=NOW + 120)
    await conn.commit()
    # A second composed read after commit is exactly the post-restart path.
    active, src = await cs.read_active_effects(db, chat_id=CHAT, now=NOW)
    assert src == cs.SOURCE_OK
    assert [item.target_user_id for item in active] == [60]


@pytest.mark.asyncio
async def test_unavailable_source_is_not_none():
    summary = await cs.read_summary(None, chat_id=CHAT, now=NOW)
    assert summary.sources["effects"] == cs.SOURCE_UNAVAILABLE
    assert summary.sources["votes"] == cs.SOURCE_UNAVAILABLE
    assert summary.effects == [] and summary.votes == []


# ── votes + obligations + personality + history ────────────────────────────


@pytest.mark.asyncio
async def test_open_votes_and_history_from_shop_votes():
    db, conn = await _memory_db()
    await conn.execute(shop_votes.SHOP_VOTES_DDL)
    await conn.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("v-open", "moderation", "o1", "g1", CHAT, "chat:%d" % CHAT, 7, 1,
         shop_votes.VOTE_OPEN, "{}", "Замутить 42?", NOW + 600, NOW - 10,
         NOW - 10))
    await conn.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("v-done", "moderation", "o2", "g2", CHAT, "chat:%d" % CHAT, 7, 1,
         shop_votes.VOTE_EXECUTED, "{}", "Старое", NOW - 100, NOW - 900,
         NOW - 100))
    await conn.commit()

    votes, src = await cs.read_open_votes(db, chat_id=CHAT, now=NOW)
    assert src == cs.SOURCE_OK
    assert [v.vote_id for v in votes] == ["v-open"]
    assert votes[0].end["remaining_seconds"] == 600

    history, hsrc = await cs.vote_history(db, chat_id=CHAT)
    assert hsrc == cs.SOURCE_OK
    assert [row["vote_id"] for row in history] == ["v-done"]


@pytest.mark.asyncio
async def test_active_and_indefinite_obligations_with_history():
    db, conn = await _memory_db()
    await md.init_schema(db)
    base = dict(owner_user_id=7, chat_id=CHAT, source_text="", source_kind="free",
                scope_key="chat:%d" % CHAT, created_at=NOW - 10,
                updated_at=NOW - 10)
    await conn.execute(
        "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, "
        "scope_key, source_text, source_kind, revision, generation, state, "
        "trigger_json, steps_json, limits_json, targets_json, run_count, "
        "created_at, updated_at, idempotency_key, next_due_at, expires_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("dir-live", 7, CHAT, "chat:%d" % CHAT, "Пиши латиницей", "free", 1, 1,
         md.STATE_ACTIVE, json.dumps({"kind": md.TRIGGER_INTERVAL}),
         json.dumps([{"action": "behavior"}]), "{}",
         json.dumps({"target_user_id": 7}), 0, NOW - 10, NOW - 10,
         "idem-live", NOW + 300, None))
    await conn.execute(
        "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, "
        "scope_key, source_text, source_kind, revision, generation, state, "
        "trigger_json, steps_json, limits_json, targets_json, run_count, "
        "created_at, updated_at, idempotency_key, next_due_at, expires_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("dir-done", 7, CHAT, "chat:%d" % CHAT, "Старое дело", "free", 1, 1,
         md.STATE_COMPLETED, json.dumps({"kind": md.TRIGGER_AT}),
         json.dumps([{"action": "behavior"}]), "{}", "{}", 1, NOW - 900,
         NOW - 100, "idem-done", None, NOW - 200))
    await conn.commit()

    active, src = await cs.read_active_obligations(db, chat_id=CHAT, now=NOW)
    assert src == cs.SOURCE_OK
    assert [o.directive_id for o in active] == ["dir-live"]
    assert active[0].end["indefinite"] is True          # expires_at NULL
    assert active[0].next_run_ts == NOW + 300

    history, hsrc = await cs.read_obligation_history(db, chat_id=CHAT, now=NOW)
    assert hsrc == cs.SOURCE_OK
    assert [row["directive_id"] for row in history] == ["dir-done"]


@pytest.mark.asyncio
async def test_temporary_personality_is_active_until_exact_end(monkeypatch):
    from services import chat_params as chat_params_module

    document = {"core_text": "говори как кот", "expires_at": NOW + 1200,
                "revision": 2}

    async def _fake_get_chat_param(chat_id, key, default=None):
        return document

    monkeypatch.setattr(chat_params_module, "get_chat_param",
                        _fake_get_chat_param)
    doc = await cs.read_active_personality(CHAT, now=NOW)
    assert doc is not None
    assert doc["remaining_seconds"] == 1200
    assert doc["scope"] == "chat"


# ── actual Telegram state vs internal record ───────────────────────────────


class _Member:
    def __init__(self, status, until=0, can_send=True):
        self.status = status
        self.until_date = until
        self.is_member = status not in ("kicked", "banned")
        for name in ("can_send_messages", "can_send_audios",
                     "can_send_documents", "can_send_photos",
                     "can_send_videos", "can_send_video_notes",
                     "can_send_voice_notes", "can_send_polls",
                     "can_send_other_messages", "can_add_web_page_previews"):
            setattr(self, name, can_send if name != "can_send_messages"
                    else can_send)


class _Bot:
    def __init__(self, member):
        self._member = member
        self.member_calls = 0

    async def get_chat_member(self, chat_id, user_id):
        self.member_calls += 1
        if isinstance(self._member, Exception):
            raise self._member
        return self._member


@pytest.mark.asyncio
async def test_actual_telegram_state_for_manual_admin_mute():
    bot = _Bot(_Member("restricted", until=NOW + 900, can_send=False))
    actual = await cs.moderation_actual(bot, chat_id=CHAT, user_id=42, now=NOW)
    assert actual["status"] == cs.SOURCE_OK
    assert actual["muted"] is True and actual["banned"] is False
    assert actual["mute"]["remaining_seconds"] == 900


@pytest.mark.asyncio
async def test_actual_state_unavailable_is_unknown():
    bot = _Bot(RuntimeError("telegram down"))
    actual = await cs.moderation_actual(bot, chat_id=CHAT, user_id=42, now=NOW)
    assert actual["status"] == cs.SOURCE_UNKNOWN
    assert actual["muted"] is None


# ── tool dispatch: read-only, mismatch, privacy, L1 selection ─────────────


async def _dispatch(db: _Db, bot, arguments, *, chat_id=CHAT):
    router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None, db=db))
    ctx = ToolContext(chat_id, "бот, что там с 42, он ещё в бане?",
                      bot=bot, user_id=7, turn_as_of=NOW)
    raw = await router.dispatch("get_current_state", arguments, ctx)
    return json.loads(raw)


@pytest.mark.asyncio
async def test_dispatch_reports_actual_vs_recorded_mismatch_read_only():
    db, conn = await _memory_db()
    await _journal(db)
    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await conn.commit()
    before = await effects.get_effect(conn, "mute:42")
    bot = _Bot(_Member("member"))          # admin lifted it manually
    payload = await _dispatch(db, bot, {"scope": "moderation", "user_id": 42})

    assert payload["status"] == "ok"
    assert payload["actual"]["muted"] is False
    assert payload["recorded"] is not None      # internal record still says mute
    assert payload["mismatch"] is True          # surfaced, not hidden
    # Read-only: no purchase/apply path touched, journal unchanged.
    after = await effects.get_effect(conn, "mute:42")
    assert after["state"] == before["state"]
    assert bot.member_calls == 1
    tables = await conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='shop_orders'")
    assert await tables.fetchone() is None


@pytest.mark.asyncio
async def test_dispatch_ignores_model_supplied_chat_id():
    db, conn = await _memory_db()
    await _journal(db)
    await conn.commit()
    bot = _Bot(_Member("member"))
    # Not a declared schema property: a model cannot redirect the read.
    payload = await _dispatch(db, bot,
                              {"scope": "all", "chat_id": -999}, chat_id=CHAT)
    assert payload["chat_id"] == CHAT


@pytest.mark.asyncio
async def test_dispatch_reports_unavailable_sources_honestly():
    payload = await _dispatch(None, None, {"scope": "all"})
    assert payload["status"] == "ok"
    assert payload["sources"]["obligations"] == cs.SOURCE_UNAVAILABLE
    assert payload["effects"] == []


def test_natural_query_selects_read_path_via_existing_capability_map():
    from services import direct_capabilities as caps
    from services.tool_schemas import active_tools

    announced = [t["function"]["name"] for t in active_tools(True, True)]
    resolved, rejected = caps.resolve_capabilities(["current_state"], announced)
    assert resolved == ["get_current_state"]
    assert rejected == []
    assert caps.capability_for_tool("get_current_state") == "current_state"
    # Ordinary read is allowed without a purchase/grant barrier.
    from services import action_policy
    decision = action_policy.decide(
        ToolContext(CHAT, "кто сейчас замучен?", user_id=7),
        "get_current_state", {})
    assert decision.allowed


# ── compact context block ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_context_block_compact_and_empty_when_no_state():
    from services.shop_claims import SHOP_SERVICE_CLAIMS_DDL
    from services.shop_store import SHOP_ORDERS_DDL

    db, conn = await _memory_db()
    await _journal(db)
    # Empty but readable sources (empty is not "unavailable").
    await md.init_schema(db)
    await conn.execute(shop_votes.SHOP_VOTES_DDL)
    await conn.execute(SHOP_ORDERS_DDL)
    await conn.execute(SHOP_SERVICE_CLAIMS_DDL)
    await conn.commit()
    empty = await cs.context_block(db, chat_id=CHAT, now=NOW)
    assert empty == ""

    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await conn.commit()
    block = await cs.context_block(db, chat_id=CHAT, now=NOW)
    assert "<Current_State>" in block
    assert "мут" in block and "42" in block
    assert "осталось 1 ч" in block
    # Compact: no full history / no ids of finished operations.
    assert "history" not in block


# ── shop services: paid != active; pending; claims; privacy ────────────────


def _iso(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def _make_order(*, order_id: str, product: str, status: str,
                financial: str, duration: int, frozen_at: int,
                endless: bool = False, chat_id: int = CHAT,
                buyer: int = 7):
    from services.shop_catalog import (
        AuthorizationSource, Directive, ProductKey, ProductScope, Quote)
    from services.shop_orders import FinancialState, Order, OrderStatus

    pk = ProductKey(product)
    source = (AuthorizationSource.ZERO_PRICE
              if financial in ("zero_price", "admin_bypass")
              else AuthorizationSource.STARS)
    quote = Quote(
        quote_id="q-" + order_id, revision=1, product_key=pk,
        scope=ProductScope.CHAT, chat_id=chat_id, origin_chat_id=chat_id,
        duration_seconds=(0 if endless else int(duration)),
        directives=(Directive.CORE_OVERRIDE,), list_price_xtr=0,
        actual_price_xtr=0, currency="XTR", authorization_source=source,
        pricing_revision="r1", nonce="n1",
        terms=({"indefinite": True} if endless
               else {"duration_seconds": int(duration)}),
        frozen_at=_iso(frozen_at))
    return Order(
        order_id=order_id, product_key=pk, buyer_user_id=buyer,
        chat_id=chat_id, origin_chat_id=chat_id,
        status=OrderStatus(status), quote=quote, draft_revision=0,
        created_at=_iso(frozen_at), updated_at=_iso(frozen_at), version=1,
        financial_state=FinancialState(financial))


@pytest.mark.asyncio
async def test_services_active_vs_paid_pending_and_privacy(tmp_path):
    from services.shop_store import SQLiteShopStore
    from services.shop_orders import OrderStatus

    path = str(tmp_path / "shop.db")
    store = SQLiteShopStore(path)
    store.create(_make_order(
        order_id="o-active", product="personality", status="delivered",
        financial="zero_price", duration=3600, frozen_at=NOW - 100))
    store.create(_make_order(
        order_id="o-pending", product="task", status="paid",
        financial="stars_paid", duration=0, frozen_at=NOW - 100))
    store.create(_make_order(
        order_id="o-admin", product="personality", status="executing",
        financial="admin_bypass", duration=1800, frozen_at=NOW - 50))
    store.create(_make_order(
        order_id="o-old", product="personality", status="delivered",
        financial="zero_price", duration=3600, frozen_at=NOW - 7200))
    store.create(_make_order(
        order_id="o-other", product="personality", status="delivered",
        financial="zero_price", duration=3600, frozen_at=NOW - 100,
        chat_id=-1009999999))
    store.close()

    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    db = _Db(conn)
    services, src = await cs.read_active_services(
        db, chat_id=CHAT, now=NOW, viewer_user_id=7)
    assert src == cs.SOURCE_OK
    by_order = {item.order_id: item for item in services}
    assert "o-other" not in by_order
    assert by_order["o-active"].phase == "active"
    assert by_order["o-active"].free is True and by_order["o-active"].paid is False
    assert by_order["o-active"].end["remaining_seconds"] == 3500
    assert by_order["o-active"].owner_user_id == 7   # viewer is the buyer
    assert by_order["o-admin"].phase == "active"
    assert by_order["o-admin"].free is True and by_order["o-admin"].paid is False
    assert by_order["o-pending"].phase == "pending"
    assert by_order["o-pending"].paid is True
    assert by_order["o-old"].phase == "finished"

    # A different viewer sees no buyer identity (privacy).
    services2, _ = await cs.read_active_services(
        db, chat_id=CHAT, now=NOW, viewer_user_id=8)
    by2 = {item.order_id: item for item in services2}
    assert by2["o-active"].owner_user_id is None
    # Read-only: statuses are unchanged.
    row = await (await conn.execute(
        "SELECT status FROM shop_orders WHERE order_id='o-active'")).fetchone()
    assert row["status"] == OrderStatus.DELIVERED.value
    await conn.close()


@pytest.mark.asyncio
async def test_services_held_claim_makes_pending_order_active(tmp_path):
    from services.shop_claims import SHOP_SERVICE_CLAIMS_DDL
    from services.shop_store import SQLiteShopStore

    path = str(tmp_path / "shop.db")
    store = SQLiteShopStore(path)
    store.create(_make_order(
        order_id="o-exec", product="task", status="executing",
        financial="stars_paid", duration=0, frozen_at=NOW - 100))
    store.close()
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    await conn.execute(SHOP_SERVICE_CLAIMS_DDL)
    await conn.execute(
        "INSERT INTO shop_service_claims (resource_key, holder_order_id, "
        "holder_user_id, mode, state, protected, active_until, created_at, "
        "updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("behavior.rule:chat:%d:user:7:language" % CHAT, "o-exec", 7,
         "shared", "held", 0, NOW + 600, NOW, NOW))
    await conn.commit()
    db = _Db(conn)
    services, _ = await cs.read_active_services(db, chat_id=CHAT, now=NOW)
    by_order = {item.order_id: item for item in services}
    assert by_order["o-exec"].phase == "active"
    assert by_order["o-exec"].end["remaining_seconds"] == 600
    assert by_order["o-exec"].claim["state"] == "held"
    await conn.close()


@pytest.mark.asyncio
async def test_services_empty_vs_unavailable(tmp_path):
    from services.shop_store import SQLiteShopStore

    path = str(tmp_path / "shop.db")
    SQLiteShopStore(path).close()
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    services, src = await cs.read_active_services(
        _Db(conn), chat_id=CHAT, now=NOW)
    assert services == [] and src == cs.SOURCE_OK
    await conn.close()
    services, src = await cs.read_active_services(None, chat_id=CHAT, now=NOW)
    assert services == [] and src == cs.SOURCE_UNAVAILABLE


# ── approved/executing votes are pending execution, not active effect ──────


@pytest.mark.asyncio
async def test_pending_execution_votes_are_separate():
    db, conn = await _memory_db()
    await conn.execute(shop_votes.SHOP_VOTES_DDL)
    insert = ("INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, "
              "chat_id, scope_key, buyer_user_id, revision, state, "
              "intent_json, question, closes_at, created_at, updated_at) "
              "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    for vote_id, state in (("v-open", shop_votes.VOTE_OPEN),
                           ("v-approved", shop_votes.VOTE_APPROVED),
                           ("v-executing", shop_votes.VOTE_EXECUTING)):
        await conn.execute(insert, (vote_id, "moderation", "o", "g", CHAT,
                                    "chat:%d" % CHAT, 7, 1, state, "{}",
                                    "Замутить 42?", 0, NOW - 10, NOW - 10))
    await conn.commit()
    pending, src = await cs.read_pending_execution_votes(
        db, chat_id=CHAT, now=NOW)
    assert src == cs.SOURCE_OK
    assert [row["vote_id"] for row in pending] == ["v-approved", "v-executing"]
    open_votes, _ = await cs.read_open_votes(db, chat_id=CHAT, now=NOW)
    assert [v.vote_id for v in open_votes] == ["v-open"]


# ── actual vs recorded: end / indefinite / unknown / manual duration ───────


def _recorded(end: dict | None, capability: str = "mute") -> dict | None:
    if end is None:
        return None
    return {"capability": capability, "end": end}


def test_compare_moderation_matrix():
    finite = {"expires_at": NOW + 900, "indefinite": False,
              "remaining_seconds": 900}
    other = {"expires_at": NOW + 3600, "indefinite": False,
             "remaining_seconds": 3600}
    indefinite = {"expires_at": None, "indefinite": True,
                  "remaining_seconds": None}
    unknown = {"expires_at": None, "indefinite": False,
               "remaining_seconds": None, "unknown_end": True}
    actual = {"status": cs.SOURCE_OK, "muted": True, "mute": finite,
              "banned": False}

    same = cs.compare_moderation(actual, _recorded(finite))
    assert same["mismatch"] is False and same["reason"] == "match"
    assert same["authoritative"]["remaining_seconds"] == 900

    changed = cs.compare_moderation(actual, _recorded(other))
    assert changed["mismatch"] is True and changed["reason"] == "end_mismatch"
    # Remaining time uses the verified Telegram end, not the stale record.
    assert changed["authoritative"]["remaining_seconds"] == 900

    indef = {"status": cs.SOURCE_OK, "muted": True, "mute": indefinite,
             "banned": False}
    assert cs.compare_moderation(indef, _recorded(indefinite))["mismatch"] is False
    assert cs.compare_moderation(indef, _recorded(finite))["reason"] == \
        "indefinite_mismatch"
    assert cs.compare_moderation(indef, _recorded(unknown))["reason"] == \
        "unknown_vs_indefinite"

    removed = {"status": cs.SOURCE_OK, "muted": False, "banned": False}
    assert cs.compare_moderation(removed, _recorded(finite))["reason"] == \
        "recorded_only"
    external = cs.compare_moderation(actual, None)
    assert external["reason"] == "external_only" and external["mismatch"] is True
    unknown_actual = cs.compare_moderation(
        {"status": cs.SOURCE_UNKNOWN}, _recorded(finite))
    assert unknown_actual["mismatch"] is None


@pytest.mark.asyncio
async def test_dispatch_manual_duration_mismatch_uses_telegram_end():
    db, conn = await _memory_db()
    await _journal(db)
    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await conn.commit()
    bot = _Bot(_Member("restricted", until=NOW + 900, can_send=False))
    payload = await _dispatch(db, bot, {"scope": "moderation", "user_id": 42})
    comparison = payload["comparison"]
    assert comparison["mismatch"] is True
    assert comparison["reason"] == "end_mismatch"
    assert payload["authoritative_remaining_seconds"] == 900
    assert payload["recorded"]["end"]["remaining_seconds"] == 3600
    after = await effects.get_effect(conn, "mute:42")
    assert after["state"] == "applied"          # read did not mutate


# ── participant temporary personality: viewer-only discovery ──────────────


@pytest.mark.asyncio
async def test_participant_personality_only_for_viewer(monkeypatch):
    from services import chat_params as chat_params_module
    from services.shop_personality_session import personality_user_key

    viewer_key = personality_user_key(7)
    document = {"core_text": "говори как кот", "expires_at": NOW + 1200,
                "revision": 2}

    async def _fake_get_chat_param(chat_id, key, default=None):
        return document if key == viewer_key else None

    monkeypatch.setattr(chat_params_module, "get_chat_param",
                        _fake_get_chat_param)
    db, conn = await _memory_db()
    summary = await cs.read_summary(
        db, chat_id=CHAT, now=NOW, viewer_user_id=7)
    assert summary.personality_participant is not None
    assert summary.personality_participant["remaining_seconds"] == 1200
    assert "текущего участника 7" in cs.render_block(summary)

    other = await cs.read_summary(
        db, chat_id=CHAT, now=NOW, viewer_user_id=8)
    assert other.personality_participant is None
    assert "текущего участника" not in cs.render_block(other)

    payload = await _dispatch(db, None, {"scope": "personality"},
                              chat_id=CHAT)
    assert payload["personality_participant"]["target_user_id"] == 7


# ── wiring/read-only for services through the existing tool ────────────────


@pytest.mark.asyncio
async def test_dispatch_services_is_read_only(tmp_path):
    from services.shop_store import SQLiteShopStore

    path = str(tmp_path / "shop.db")
    store = SQLiteShopStore(path)
    store.create(_make_order(
        order_id="o-active", product="personality", status="delivered",
        financial="zero_price", duration=3600, frozen_at=NOW - 100))
    store.close()
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    db = _Db(conn)
    before = await (await conn.execute(
        "SELECT COUNT(*) AS n, GROUP_CONCAT(status) AS s FROM shop_orders"
    )).fetchone()
    payload = await _dispatch(db, None, {"scope": "services"})
    assert payload["status"] == "ok"
    assert [item["order_id"] for item in payload["services"]] == ["o-active"]
    assert payload["services"][0]["owner_user_id"] == 7
    after = await (await conn.execute(
        "SELECT COUNT(*) AS n, GROUP_CONCAT(status) AS s FROM shop_orders"
    )).fetchone()
    assert (after["n"], after["s"]) == (before["n"], before["s"])
    await conn.close()


# ── live 2.58.337 cause: L1 selected current_state, executor dropped it ────


class _StateRouter:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, dict(arguments or {})))
        return json.dumps(self.payload, ensure_ascii=False)


def test_current_state_capability_derives_existing_tool_step():
    plan = l1.L1Plan(
        capabilities_needed=("current_state",),
        target_user_id=34,  # speech addressee is NOT a moderation target
        capability_arguments={"get_current_state": {"user_id": 34}})
    steps, limitations = dx.derive_simple_steps(
        plan, query="он ещё в муте?", ctx=ToolContext(CHAT, "q", user_id=7),
        announced={"get_current_state"})
    assert [step["tool"] for step in steps] == ["get_current_state"]
    assert steps[0]["arguments"] == {"scope": "all", "user_id": 34}
    assert not [line for line in limitations
                if "нет дет. деривации" in line]


def test_current_state_without_target_is_chat_wide():
    plan = l1.L1Plan(capabilities_needed=("current_state",),
                     target_user_id=34)
    steps, _ = dx.derive_simple_steps(
        plan, query="что сейчас в работе?", announced={"get_current_state"})
    # target_user_id is a speech addressee, never promoted to tool target.
    assert steps[0]["arguments"] == {"scope": "all"}


@pytest.mark.asyncio
async def test_current_state_step_really_dispatches(monkeypatch):
    async def _limits(_chat_id):
        return tool_loop.resolve_chain_limits(budgets_enabled=False)

    monkeypatch.setattr(dx, "resolve_chain_limits_for", _limits)
    plan = l1.L1Plan(
        capabilities_needed=("current_state",), target_user_id=34,
        capability_arguments={"get_current_state": {"user_id": 34}})
    router = _StateRouter({
        "status": "ok", "chat_id": CHAT,
        "effects": [{"capability": "mute", "target_user_id": 34,
                     "expires_at": NOW + 600, "indefinite": False,
                     "remaining_seconds": 600}],
        "sources": {"effects": "ok"}})
    result = await dx.run_simple_tools(
        plan=plan, router=router,
        ctx=ToolContext(CHAT, "он ещё в муте?", user_id=7),
        query="он ещё в муте?", chat_id=CHAT, correlation_id="cs-live-1",
        announced={"get_current_state"})
    assert result is not None
    assert router.calls == [("get_current_state",
                             {"scope": "all", "user_id": 34})]
    assert [src.tool for src in result.evidence_sources] == [
        "get_current_state"]
    assert all(src.status != "unsupported"
               for src in result.evidence_sources)


# ── CS-01: private participant overlay never leaks to a foreign viewer ──────


class _Aliases:
    def __init__(self, mapping):
        self._aliases = dict(mapping)

    def resolve(self, uid, fallback=None, _=None):
        return self._aliases.get(str(uid), fallback)

    def canon_name(self, name):
        return name


async def _overlay_fixture(monkeypatch, tmp_path):
    from services import chat_params as chat_params_module
    from services.shop_personality_session import personality_user_key

    docs = {
        personality_user_key(7): {"core_text": "own-seven",
                                  "expires_at": NOW + 700, "revision": 7},
        personality_user_key(42): {"core_text": "private-forty-two",
                                   "expires_at": NOW + 4200, "revision": 42},
    }

    async def _fake_get_chat_param(chat_id, key, default=None):
        return docs.get(key)

    monkeypatch.setattr(chat_params_module, "get_chat_param",
                        _fake_get_chat_param)
    db, conn = await _memory_db()
    await _journal(db)
    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await conn.commit()
    return db, conn


@pytest.mark.asyncio
async def test_private_overlay_for_foreign_uid_is_not_exposed(monkeypatch,
                                                             tmp_path):
    db, conn = await _overlay_fixture(monkeypatch, tmp_path)
    bot = _Bot(_Member("restricted", until=NOW + 900, can_send=False))
    payload = await _dispatch(
        db, bot, {"scope": "personality", "user_id": 42})
    blob = json.dumps(payload, ensure_ascii=False)
    assert "private-forty-two" not in blob
    assert "4200" not in blob
    overlay = payload.get("personality_participant")
    assert overlay is None or overlay["target_user_id"] == 7
    # Public moderation state of the target remains readable.
    mod = await _dispatch(db, bot, {"scope": "moderation", "user_id": 42})
    assert mod["actual"]["status"] == cs.SOURCE_OK
    assert mod["actual"]["muted"] is True
    assert "private-forty-two" not in json.dumps(mod, ensure_ascii=False)


@pytest.mark.asyncio
async def test_private_overlay_alias_path_uses_trusted_viewer(monkeypatch,
                                                             tmp_path):
    db, conn = await _overlay_fixture(monkeypatch, tmp_path)
    router = ToolRouter(ToolDeps(
        search=None, memory=None, aliases=_Aliases({"42": "FORTYTWO"}),
        db=db))
    ctx = ToolContext(CHAT, "что за личность у FORTYTWO", bot=None,
                      user_id=7, turn_as_of=NOW)
    raw = await router.dispatch(
        "get_current_state", {"scope": "personality", "person": "FORTYTWO"},
        ctx)
    payload = json.loads(raw)
    blob = json.dumps(payload, ensure_ascii=False)
    assert "private-forty-two" not in blob
    assert payload["subject"]["user_id"] == 42
    overlay = payload.get("personality_participant")
    assert overlay is None or overlay["target_user_id"] == 7

    own_raw = await router.dispatch(
        "get_current_state", {"scope": "personality", "user_id": 7}, ctx)
    own = json.loads(own_raw)
    assert own["personality_participant"]["target_user_id"] == 7
    assert own["personality_participant"]["revision"] == 7


# ── CS-03: unknown becomes unavailable, not empty ─────────────────────────


async def _full_empty_schema(db, conn):
    from services.shop_claims import SHOP_SERVICE_CLAIMS_DDL
    from services.shop_store import SHOP_ORDERS_DDL

    await effects.ensure_journal_schema(conn)
    await md.init_schema(db)
    await conn.execute(shop_votes.SHOP_VOTES_DDL)
    await conn.execute(SHOP_ORDERS_DDL)
    await conn.execute(SHOP_SERVICE_CLAIMS_DDL)
    await conn.commit()


@pytest.mark.asyncio
async def test_missing_obligations_table_is_unavailable_not_empty():
    db, conn = await _memory_db()
    await _journal(db)
    obligations, src = await cs.read_active_obligations(
        db, chat_id=CHAT, now=NOW)
    assert obligations == [] and src == cs.SOURCE_UNAVAILABLE
    history, hsrc = await cs.read_obligation_history(db, chat_id=CHAT, now=NOW)
    assert history == [] and hsrc == cs.SOURCE_UNAVAILABLE
    summary = await cs.read_summary(db, chat_id=CHAT, now=NOW)
    assert summary.sources["obligations"] == cs.SOURCE_UNAVAILABLE
    assert "поручения" in cs.render_block(summary)
    payload = await _dispatch(db, None, {"scope": "all"})
    assert payload["sources"]["obligations"] == cs.SOURCE_UNAVAILABLE


@pytest.mark.asyncio
async def test_readable_empty_obligations_is_ok():
    db, conn = await _memory_db()
    await _full_empty_schema(db, conn)
    obligations, src = await cs.read_active_obligations(
        db, chat_id=CHAT, now=NOW)
    assert obligations == [] and src == cs.SOURCE_OK
    history, hsrc = await cs.read_obligation_history(db, chat_id=CHAT, now=NOW)
    assert history == [] and hsrc == cs.SOURCE_OK
    summary = await cs.read_summary(db, chat_id=CHAT, now=NOW)
    assert summary.sources["obligations"] == cs.SOURCE_OK
    assert summary.unavailable_sections == []
    assert await cs.context_block(db, chat_id=CHAT, now=NOW) == ""


@pytest.mark.asyncio
async def test_partial_live_failure_keeps_other_sources(monkeypatch):
    from services import managed_directives as md_module

    db, conn = await _memory_db()
    await _full_empty_schema(db, conn)
    await _add_effect(conn, key="mute:42", capability="mute", user_id=42,
                      until=NOW + 3600)
    await conn.commit()

    async def _boom(*a, **k):
        raise RuntimeError("live store down")

    monkeypatch.setattr(md_module, "list_live_for_chat", _boom)
    summary = await cs.read_summary(db, chat_id=CHAT, now=NOW)
    assert summary.sources["obligations"] == cs.SOURCE_UNAVAILABLE
    assert summary.sources["effects"] == cs.SOURCE_OK
    assert len(summary.effects) == 1
    block = cs.render_block(summary)
    assert "поручения" in block and "мут" in block


# ── CS-02: L1 planner actually receives the compact state ─────────────────


@pytest.mark.asyncio
async def test_l1_and_writer_receive_active_state(monkeypatch, tmp_path):
    from services.database import DatabaseService
    from tests.test_asap7_direct_l1 import _FakeLLM, _drive, _plan_json

    d = DatabaseService(str(tmp_path / "l1state.db"))
    await d.initialize()
    await md.init_schema(d)
    now = int(time.time())
    l1_chat = -1001234567890
    await d.db.execute(
        "INSERT INTO action_directives (directive_id, owner_user_id, chat_id, "
        "scope_key, source_text, source_kind, revision, generation, state, "
        "trigger_json, steps_json, limits_json, targets_json, run_count, "
        "created_at, updated_at, idempotency_key, next_due_at, expires_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("dir-l1", 7, l1_chat, "chat:%d" % l1_chat,
         "Пиши Лайтворкеру только на латинице", "free", 1, 1, md.STATE_ACTIVE,
         json.dumps({"kind": md.TRIGGER_INTERVAL}),
         json.dumps([{"action": "behavior"}]), "{}",
         json.dumps({"addressed_user_id": 42, "user_id": 42}), 0,
         now - 10, now - 10, "idem-l1", now + 600, None))
    await d.db.commit()

    llm = _FakeLLM(l1=_plan_json(), l2="готово")
    svc, react, bot, msg, user = _drive(
        monkeypatch, "что там с поручением?", llm=llm)
    svc.db = d
    pre_block = await cs.context_block(
        d, chat_id=l1_chat, viewer_user_id=getattr(user, "id", None))
    assert "латинице" in pre_block
    await svc.handle(bot, msg, user)

    l1_text = "".join(str(m.get("content"))
                      for m in llm.last_messages("l1_planner"))
    assert "ТЕКУЩЕЕ СОСТОЯНИЕ" in l1_text
    assert "латинице" in l1_text
    assert "42" in l1_text

    writer_text = "".join(str(m.get("content"))
                          for m in llm.last_messages("l2_writer"))
    assert "<Current_State>" in writer_text
    assert "латинице" in writer_text and "42" in writer_text
    await d.close()
