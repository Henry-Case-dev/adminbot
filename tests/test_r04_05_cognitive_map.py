"""R04-05 — performance/root-cause + endpoint cache contract for cognitive map.

Covers the measured bottleneck fix (graph_snapshot bounded work and deterministic
semantics) and the scope/rights/freshness-aware endpoint cache. Does not use
production data or chat contents.
"""
from __future__ import annotations

import types

import pytest
import pytest_asyncio

from web.api import cognitive_map as cm


@pytest_asyncio.fixture
async def db():
    from services.database import DatabaseService
    service = DatabaseService(":memory:")
    await service.initialize()
    yield service
    await service.close()


async def _node(db, chat_id, name, etype="user"):
    return await db.upsert_node(chat_id, name, etype)


async def _fact(db, chat_id, text, importance=4, kind="fact"):
    return await db.insert_graph_fact(
        chat_id, text, "derived_belief" if kind == "belief" else "chat_history",
        None, importance=importance, kind=kind)


async def _edge(db, source, target, relation="rel", *, weight=1, fact_id=None):
    await db.upsert_edge(source, target, relation,
                         weight_increment=weight, fact_id=fact_id)


def _payload(chat_id, state="partial", marker="x"):
    mode = "chat" if chat_id is not None else "global"
    return {
        "version": "cog-map/1", "generated_at": 1766000000, "state": state,
        "scope": {"mode": mode, "chat_id": chat_id},
        "degraded": {"active": state == "degraded",
                     "not_loaded": ["graph"] if state == "degraded" else []},
        "nodes": [], "edges": [], "marker": marker,
    }


class TestGraphSnapshotOptimization:
    @pytest.mark.asyncio
    async def test_multiword_belief_multiplier_and_substring_boundary(self, db):
        """R04-05: token-phrase windows preserve exact token-boundary semantics."""
        tema = await _node(db, 1, "тема дня")
        other = await _node(db, 1, "рядом")
        fid = await _fact(db, 1, "тема дня рядом", 4)
        await _edge(db, tema, other, fact_id=fid)
        rival = await _node(db, 1, "соперник")
        r2 = await _node(db, 1, "соперник_два")
        fid2 = await _fact(db, 1, "соперник важен", 5)
        await _edge(db, rival, r2, fact_id=fid2)
        await _fact(db, 1, "тема дня всегда права", 7, kind="belief")
        snap = await db.graph_snapshot(chat_id=1, seed_nodes=1)
        got = {n["label"] for n in snap["nodes"]}
        assert "тема дня" in got and "соперник" not in got

    @pytest.mark.asyncio
    async def test_belief_windows_match_padded_semantics(self, db):
        tokens = ["тема", "дня", "система", "кофе"]
        token_set = set(tokens)
        padded = " " + " ".join(tokens) + " "
        windows = db._belief_phrase_windows(tokens, {2})
        cases = ["тема дня", "дня тема", "тема", "система", "тем", "кофе дня"]
        for name in cases:
            fast = db._belief_name_participates(
                name, token_set, padded, phrase_windows=windows)
            slow = db._belief_name_participates(name, token_set, padded)
            assert fast == slow, name

    @pytest.mark.asyncio
    async def test_snapshot_deterministic_and_connected_both_scopes(self, db):
        a = await _node(db, 1, "Альфа")
        b = await _node(db, 2, "Бета")
        a2 = await _node(db, 1, "Связь")
        b2 = await _node(db, 2, "Связь")
        f1 = await _fact(db, 1, "важный факт", 8)
        f2 = await _fact(db, 2, "другой факт", 7)
        await _edge(db, a, a2, fact_id=f1)
        await _edge(db, b, b2, fact_id=f2)
        g1 = await db.graph_snapshot(chat_id=None)
        g2 = await db.graph_snapshot(chat_id=None)
        assert g1 == g2
        assert {n["label"] for n in g1["nodes"]} == {"Альфа", "Связь", "Бета"}
        chat1 = await db.graph_snapshot(chat_id=1)
        assert {n["label"] for n in chat1["nodes"]} == {"Альфа", "Связь"}
        assert all(e["from"] in {n["id"] for n in chat1["nodes"]}
                   for e in chat1["edges"])


class TestEndpointCache:
    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        cm._MAP_CACHE.clear()
        yield
        cm._MAP_CACHE.clear()

    @pytest.mark.asyncio
    async def test_cache_scope_rights_fresh_and_degraded(self, db, monkeypatch):
        calls = []

        async def fake_build(_db, chat_id=None):
            calls.append(chat_id)
            return _payload(chat_id, marker=str(len(calls)))

        monkeypatch.setattr(cm, "build_cognitive_map", fake_build)
        monkeypatch.setattr(cm, "_require_global_admin", lambda *a, **k: None)
        monkeypatch.setattr(cm, "_db_or_503", lambda: db)
        user1 = types.SimpleNamespace(id=1)
        user2 = types.SimpleNamespace(id=2)

        first = await cm.memory_cognitive_map(request=None, user=user1,
                                              chat_id=-1)
        second = await cm.memory_cognitive_map(request=None, user=user1,
                                               chat_id=-1)
        assert calls == [-1]
        assert second is first, "same scope+user reuses cached projection"

        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-2)
        assert calls == [-1, -2], "chat scope is a separate cache key"
        await cm.memory_cognitive_map(request=None, user=user2, chat_id=-1)
        assert calls == [-1, -2, -1], "rights identity is part of the key"

        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1,
                                      fresh=True)
        assert calls == [-1, -2, -1, -1], "fresh bypasses cache and refreshes"

        # TTL expiry
        cm._MAP_CACHE_TTL_S = -1
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1)
        cm._MAP_CACHE_TTL_S = 15.0
        assert len(calls) == 5

        # degraded projections are never cached
        async def degraded_build(_db, chat_id=None):
            calls.append(("deg", chat_id))
            return _payload(chat_id, state="degraded")

        monkeypatch.setattr(cm, "build_cognitive_map", degraded_build)
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-999,
                                      fresh=True)
        before = len(calls)
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-999)
        assert len(calls) == before + 1, "degraded payload not cached"

    @pytest.mark.asyncio
    async def test_cache_bounded(self, db, monkeypatch):
        async def fake_build(_db, chat_id=None):
            return _payload(chat_id)

        monkeypatch.setattr(cm, "build_cognitive_map", fake_build)
        monkeypatch.setattr(cm, "_require_global_admin", lambda *a, **k: None)
        monkeypatch.setattr(cm, "_db_or_503", lambda: db)
        user = types.SimpleNamespace(id=1)
        for i in range(cm._MAP_CACHE_MAX_ENTRIES + 5):
            await cm.memory_cognitive_map(request=None, user=user,
                                          chat_id=-1000 - i)
        assert len(cm._MAP_CACHE) <= cm._MAP_CACHE_MAX_ENTRIES
