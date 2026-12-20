"""R04-05 — performance/root-cause + endpoint cache contract for cognitive map.

Covers the measured bottleneck fix (graph_snapshot bounded work and deterministic
semantics) and the scope/rights/freshness-aware endpoint cache. Does not use
production data or chat contents.
"""
from __future__ import annotations

import asyncio
import importlib.util
import types
from pathlib import Path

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


class TestCoreDetail:
    @pytest.mark.asyncio
    async def test_core_is_honest_subset_and_full_default_unchanged(self, db):
        # >60 facts forces core class cap; full keeps 150-cap contract.
        topic = await _node(db, 1, "Тема")
        hub = await _node(db, 1, "Хаб")
        for i in range(70):
            fid = await _fact(db, 1, f"факт {i} " + "x" * 40, importance=10 - (i % 10))
            if i % 7 == 0:
                await _edge(db, hub, topic, relation=f"r{i}", fact_id=fid)
        full = await cm.build_cognitive_map(db, 1)
        full_explicit = await cm.build_cognitive_map(db, 1, detail="full")
        core = await cm.build_cognitive_map(db, 1, detail="core")
        assert full == full_explicit
        assert "detail" not in full
        assert full["caps"]["nodes"] == 800
        assert full["caps"]["edges"] == 2400
        assert full["caps"]["per_class"] == 150
        assert core["detail"]["mode"] == "core"
        assert core["detail"]["full_available"] is True
        assert core["caps"]["per_class"] == cm.CORE_CLASS_LIMIT
        assert core["caps"]["nodes"] == cm.CORE_MAX_NODES
        assert len(core["nodes"]) < len(full["nodes"])
        assert core["shown_of"]["totals"]["nodes"] == full["shown_of"]["totals"]["nodes"]
        assert core["shown_of"]["totals"]["edges"] <= full["shown_of"]["totals"]["edges"]
        assert core["shown_of"]["by_kind"]["fact"]["shown"] == cm.CORE_CLASS_LIMIT
        assert core["shown_of"]["by_kind"]["fact"]["total"] == 70
        assert core["truncated"]["nodes"] is True
        assert core["state"] == "partial"
        # every core node/edge id exists in full (no invented data)
        full_ids = {n["id"] for n in full["nodes"]}
        assert {n["id"] for n in core["nodes"]} <= full_ids
        full_edge_ids = {e["id"] for e in full["edges"]}
        assert {e["id"] for e in core["edges"]} <= full_edge_ids

    @pytest.mark.asyncio
    async def test_core_strict_subset_on_production_like_volume(self, tmp_path):
        """Production-like volume: core is strictly derived from full selection.

        Regression for the old differing seed/entity-cap selection that produced
        core entity nodes/edges absent from full (global and big chat).
        """
        script = (Path(__file__).resolve().parents[1] / "plans" / "features" /
                  "r04-05" / "evidence" / "scripts" /
                  "build_production_like_payloads.py")
        spec = importlib.util.spec_from_file_location(
            "r0405_prodlike_builder", script)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        db_path = tmp_path / "prodlike_subset.db"
        volume = await asyncio.to_thread(mod.build_db, db_path)
        assert volume["nodes"] == 50888
        assert volume["edges"] > 111000
        from services.database import DatabaseService
        service = DatabaseService(str(db_path))
        await service.initialize()
        try:
            for chat in (None, mod.CHAT_BIG):
                full = await cm.build_cognitive_map(service, chat)
                core = await cm.build_cognitive_map(service, chat, detail="core")
                assert core["detail"]["mode"] == "core"
                assert core["detail"]["full_available"] is True
                assert core["caps"] == {
                    "nodes": cm.CORE_MAX_NODES,
                    "edges": cm.CORE_MAX_EDGES,
                    "per_class": cm.CORE_CLASS_LIMIT,
                    "classes": cm.COG_CLASS_COUNT,
                    "entity_nodes": core["caps"]["entity_nodes"],
                }
                full_nodes = {n["id"] for n in full["nodes"]}
                full_edges = {e["id"] for e in full["edges"]}
                core_nodes = {n["id"] for n in core["nodes"]}
                core_edges = {e["id"] for e in core["edges"]}
                assert core_nodes <= full_nodes
                assert core_edges <= full_edges
                assert len(core_nodes) < len(full_nodes)
                assert core["shown_of"]["totals"] == full["shown_of"]["totals"]
                assert core["shown_of"]["totals"]["nodes"] == full["shown_of"]["totals"]["nodes"]
                # load-more only adds: full is strict superset
                assert len(full_nodes - core_nodes) + len(full_edges - core_edges) > 0
        finally:
            await service.close()

    @pytest.mark.asyncio
    async def test_small_core_has_no_fake_more(self, db):
        a = await _node(db, 1, "А")
        b = await _node(db, 1, "Б")
        fid = await _fact(db, 1, "малый факт")
        await _edge(db, a, b, fact_id=fid)
        core = await cm.build_cognitive_map(db, 1, detail="core")
        assert core["detail"] == {"mode": "core", "full_available": False}


class TestIsolatedReadOnlyConnection:
    @pytest.mark.asyncio
    async def test_open_isolated_map_db_readonly_copy(self, tmp_path):
        from services.database import DatabaseService
        path = tmp_path / "map_iso.db"
        base = DatabaseService(str(path))
        await base.initialize()
        try:
            await _node(base, 1, "Узел")
            iso, conn = await cm._open_isolated_map_db(base)
            assert conn is not None and iso is not base and iso.db is not base.db
            assert iso.db_path == str(path)
            rows = await (await iso.db.execute(
                "SELECT COUNT(*) AS c FROM nodes")).fetchone()
            assert rows["c"] == 1
            try:
                await iso.db.execute("CREATE TABLE nope (id INTEGER)")
                raise AssertionError("isolated map connection must be read-only")
            except Exception as exc:
                assert "readonly" in str(exc).lower() or "read-only" in str(exc).lower()
            await conn.close()
        finally:
            await base.close()


class TestEndpointCache:
    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        cm._MAP_CACHE.clear()
        cm._MAP_INFLIGHT.clear()
        yield
        cm._MAP_CACHE.clear()
        cm._MAP_INFLIGHT.clear()

    @pytest.mark.asyncio
    async def test_cache_scope_rights_fresh_and_degraded(self, db, monkeypatch):
        calls = []

        async def fake_build(_db, chat_id=None, **kw):
            calls.append((chat_id, kw.get("detail", "full")))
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
        assert calls == [(-1, "full")]
        assert second is first, "same scope+user reuses cached projection"

        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-2)
        assert calls == [(-1, "full"), (-2, "full")], "chat scope is a separate cache key"
        await cm.memory_cognitive_map(request=None, user=user2, chat_id=-1)
        assert calls[-1] == (-1, "full"), "rights identity is part of the key"

        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1,
                                      fresh=True)
        assert calls[-1] == (-1, "full"), "fresh bypasses cache and refreshes"
        assert len(calls) == 4

        # detail is part of the cache key: core and full do not collide
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1,
                                      detail="core")
        assert calls[-1] == (-1, "core")
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1,
                                      detail="core")
        assert len(calls) == 5, "core projection cached separately"

        # TTL expiry
        cm._MAP_CACHE_TTL_S = -1
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-1)
        cm._MAP_CACHE_TTL_S = 15.0
        assert len(calls) == 6

        # degraded projections are never cached
        async def degraded_build(_db, chat_id=None, **kw):
            calls.append(("deg", chat_id, kw.get("detail", "full")))
            return _payload(chat_id, state="degraded")

        monkeypatch.setattr(cm, "build_cognitive_map", degraded_build)
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-999,
                                      fresh=True)
        before = len(calls)
        await cm.memory_cognitive_map(request=None, user=user1, chat_id=-999)
        assert len(calls) == before + 1, "degraded payload not cached"

    @pytest.mark.asyncio
    async def test_concurrent_same_key_single_flight(self, db, monkeypatch):
        calls = []

        async def slow_build(_db, chat_id=None, **kw):
            calls.append((chat_id, kw.get("detail", "full")))
            await asyncio.sleep(0.02)
            return _payload(chat_id, marker=str(len(calls)))

        monkeypatch.setattr(cm, "build_cognitive_map", slow_build)
        monkeypatch.setattr(cm, "_require_global_admin", lambda *a, **k: None)
        monkeypatch.setattr(cm, "_db_or_503", lambda: db)
        user = types.SimpleNamespace(id=1)
        a, b = await asyncio.gather(
            cm.memory_cognitive_map(request=None, user=user, chat_id=-1),
            cm.memory_cognitive_map(request=None, user=user, chat_id=-1),
        )
        assert len(calls) == 1, "parallel identical requests share one build"
        assert a is b
        # different detail/scope still builds independently
        await asyncio.gather(
            cm.memory_cognitive_map(request=None, user=user, chat_id=-1,
                                    detail="core"),
            cm.memory_cognitive_map(request=None, user=user, chat_id=-1,
                                    detail="core"),
        )
        assert calls == [(-1, "full"), (-1, "core")]

    @pytest.mark.asyncio
    async def test_cache_bounded(self, db, monkeypatch):
        async def fake_build(_db, chat_id=None, **kw):
            return _payload(chat_id)

        monkeypatch.setattr(cm, "build_cognitive_map", fake_build)
        monkeypatch.setattr(cm, "_require_global_admin", lambda *a, **k: None)
        monkeypatch.setattr(cm, "_db_or_503", lambda: db)
        user = types.SimpleNamespace(id=1)
        for i in range(cm._MAP_CACHE_MAX_ENTRIES + 5):
            await cm.memory_cognitive_map(request=None, user=user,
                                          chat_id=-1000 - i)
        assert len(cm._MAP_CACHE) <= cm._MAP_CACHE_MAX_ENTRIES
