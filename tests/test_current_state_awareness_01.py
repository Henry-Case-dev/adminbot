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

import aiosqlite
import pytest

from services import current_state as cs
from services import managed_directives as md
from services import obligation_effects as effects
from services import shop_votes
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
    db, conn = await _memory_db()
    await _journal(db)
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
