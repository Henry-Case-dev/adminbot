"""SFC-5-10 real-storage standard-path probe.

Runs the real product configuration stack over an isolated temp SQLite
(asyncpg-compatible shim reused from tests/test_p0_persistfix_speech_chat_scope.py):
ConfigCache -> hot_config -> ChatParamsCache -> worker_settings ->
budget_gate.resolve_budgets -> factcheck_planner.resolve_factcheck_limits ->
factcheck_planner.run_retrieval.

Only the external search provider/fetch is offline (no network). No production
code is modified and nothing is written to production.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_p0_persistfix_speech_chat_scope import (  # noqa: E402
    SqlitePg, create_schema, seed_profile,
)
from test_factcheck_resources import (  # noqa: E402
    CHAT, _Agg, _anchored_block, _anchored_plan, _offline_fetch, _plan,
)

from services import budget_gate, chat_params, hot_config  # noqa: E402
from services import factcheck_planner as fsp  # noqa: E402
from services.config_cache import ConfigCache  # noqa: E402

PROD_CHAT = -1004482340693  # production chat with explicit budgets_enabled=false

NEW_VALUES = {
    "limits.factcheck_retrieval_seconds": 120.0,
    "limits.factcheck_retrieval_seconds_max": 600.0,
    "limits.factcheck_refine_calls": 24,
    "limits.factcheck_max_queries_total": 64,
    "limits.factcheck_search_text_chars": 100000,
    "limits.factcheck_page_size": 20,
    "limits.factcheck_claim_portion": 32,
    "limits.factcheck_primary_fetches": 2,
    "limits.factcheck_excerpt_chars": 600,
}

OLD_SAVED = {
    "limits.factcheck_retrieval_seconds": 10.0,
    "limits.factcheck_retrieval_seconds_max": 45.0,
    "limits.factcheck_refine_calls": 3,
    "limits.factcheck_max_queries_total": 12,
    "limits.factcheck_search_text_chars": 8000,
    "limits.factcheck_page_size": 4,
    "limits.factcheck_claim_portion": 8,
    "limits.factcheck_primary_fetches": 2,
    "limits.factcheck_excerpt_chars": 600,
}


def _build_db(global_rows, chat_overrides=None):
    db = sqlite3.connect(":memory:", isolation_level=None,
                         check_same_thread=False)
    create_schema(db)
    for key, value, category in global_rows:
        db.execute(
            "INSERT INTO bot_settings (key, value, category, updated_at) "
            "VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
            (key, json.dumps(value), category))
    for chat_id, overrides in (chat_overrides or {}).items():
        seed_profile(db, chat_id, overrides)
    return db


async def _with_storage(global_rows, chat_overrides, fn):
    db = _build_db(global_rows, chat_overrides)
    pg = SqlitePg(db)
    cache = ConfigCache(pg=pg, retry_attempts=1, retry_delay=0)
    await cache._load_all()
    hot_config.set_config_cache(cache)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    budget_gate.reset_cache()
    try:
        return await fn()
    finally:
        chat_params.set_chat_params_cache(None)
        hot_config.set_config_cache(None)
        budget_gate.reset_cache()
        db.close()


def _global_rows(flag, limits):
    rows = [("flags.budgets_enabled", flag, "flags")]
    rows += [(k, v, "limits") for k, v in limits.items()]
    return rows


def _plan_for(chat_id, n_claims, with_refine=False):
    return dataclasses.replace(_plan(n_claims, with_refine=with_refine),
                               chat_id=chat_id)


async def _run_scenario(name, global_rows, chat_overrides, chat_id,
                        expected_flag):
    async def body():
        lim = await fsp.resolve_factcheck_limits(chat_id)
        meta = lim.as_meta()
        plan40 = _plan_for(chat_id, 40, with_refine=True)
        agg = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
        out40 = await fsp.run_retrieval(
            plan40, aggregator=agg, fetch_text=_offline_fetch)
        info = {
            "scenario": name,
            "chat_id": chat_id,
            "expected_budgets_enabled": expected_flag,
            "limits": meta,
            "run40": {
                "budgets_enabled": out40.budgets_enabled,
                "budget_source": out40.budget_source,
                "budget_known": out40.budget_known,
                "queries_attempted": out40.queries_attempted,
                "refine_queries": len([q for q in agg.calls
                                       if "уточнение" in q]),
                "budget_exhausted": out40.budget_exhausted,
                "budget_seconds": out40.budget_seconds,
                "stop_reason": out40.stop_reason,
                "limit_sources": dict(out40.limit_sources),
            },
        }
        assert out40.budgets_enabled is bool(expected_flag)
        assert lim.budgets_enabled is bool(expected_flag)
        return info

    return await _with_storage(global_rows, chat_overrides, body)


async def scenario_prod_off():
    """Exact production 2.58.389 effective config (read-only facts replicated):
    global budgets_enabled=false + global saved new values; chat override false."""
    return await _run_scenario(
        "PROD_EFFECTIVE_OFF",
        _global_rows(False, NEW_VALUES),
        {PROD_CHAT: {"flags.budgets_enabled": False}},
        PROD_CHAT, False)


async def scenario_prod_on():
    """Same production saved global values with only master ON: new values
    apply on standard path with no S14-specific manual flag/init."""
    return await _run_scenario(
        "PROD_SAVED_NEW_VALUES_ON",
        _global_rows(True, NEW_VALUES),
        {PROD_CHAT: {}},
        PROD_CHAT, True)


async def scenario_factory_on():
    """No saved limits, no flag row: factory new values apply on standard path
    (settings default budgets ON), no manual enable."""
    async def body():
        lim = await fsp.resolve_factcheck_limits(CHAT)
        plan40 = _plan_for(CHAT, 40, with_refine=True)
        agg = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
        out = await fsp.run_retrieval(
            plan40, aggregator=agg, fetch_text=_offline_fetch)
        info = {
            "scenario": "FACTORY_NEW_VALUES_ON_DEFAULT",
            "chat_id": CHAT,
            "expected_budgets_enabled": True,
            "limits": lim.as_meta(),
            "run40": {
                "budgets_enabled": out.budgets_enabled,
                "budget_source": out.budget_source,
                "queries_attempted": out.queries_attempted,
                "refine_queries": len([q for q in agg.calls
                                       if "уточнение" in q]),
                "budget_exhausted": out.budget_exhausted,
                "budget_seconds": out.budget_seconds,
                "stop_reason": out.stop_reason,
            },
        }
        assert lim.budgets_enabled is True
        assert lim.budget_source == "default"
        assert lim.base_seconds == 120.0
        assert lim.max_seconds == 600.0
        assert lim.refine_calls == 24
        assert lim.total_queries == 64
        assert lim.search_text_chars == 100000
        assert lim.page_size == 20
        assert lim.claim_portion == 32
        assert lim.primary_fetches == 2
        assert lim.excerpt_chars == 600
        assert out.queries_attempted == 64
        assert info["run40"]["refine_queries"] == 24
        assert out.budget_seconds == 600.0
        assert out.budget_exhausted is True
        return info
    return await _with_storage([], {}, body)


async def scenario_old_saved_off(flag_scope):
    """Saved old numeric budget in chat overrides + effective budgets OFF
    (from global or chat flag); standard retrieval must not enforce it."""
    if flag_scope == "global":
        global_rows = [("flags.budgets_enabled", False, "flags")]
        overrides = {CHAT: dict(OLD_SAVED)}
        expected_source = "global"
    else:
        global_rows = [("flags.budgets_enabled", True, "flags")]
        overrides = {CHAT: dict(OLD_SAVED, **{"flags.budgets_enabled": False})}
        expected_source = "chat"
    info = await _run_scenario(
        f"SAVED_OLD_OFF_{flag_scope.upper()}",
        global_rows, {CHAT: overrides[CHAT]}, CHAT, False)

    async def body():
        lim = await fsp.resolve_factcheck_limits(CHAT)
        meta = lim.as_meta()
        assert meta["budgets_enabled"] is False
        assert meta["budget_source"] == expected_source
        for key in ("base_seconds", "max_seconds", "refine_calls",
                    "total_queries", "search_text_chars",
                    "primary_fetches", "excerpt_chars"):
            assert meta[key] is None, (key, meta[key])
        assert dict(lim.sources)["flags.budgets_enabled"] == expected_source
        # saved old values are still visible as source=chat, not guessed away
        assert dict(lim.sources)["limits.factcheck_max_queries_total"] == "chat"
        # OFF end-to-end char budget: full text, no 8000-char truncation
        big = "\n\n".join(_anchored_block(i, filler=120) for i in range(1, 21))
        out_text = await fsp.run_retrieval(
            _anchored_plan(), aggregator=_Agg(big), limits=lim,
            refine_calls=0, fetch_text=_offline_fetch)
        assert out_text.search_text_truncated is False
        assert out_text.search_text == "".join(out_text.search_text_portions)
        assert out_text.search_text_total_chars > 8000
        info["limits"] = meta
        info["off_text"] = {
            "search_text_truncated": out_text.search_text_truncated,
            "search_text_total_chars": out_text.search_text_total_chars,
            "portions": len(out_text.search_text_portions),
        }
        return info
    return await _with_storage(global_rows, {CHAT: overrides[CHAT]}, body)


async def scenario_old_saved_on():
    """Positive control: same saved old numeric budget with effective ON still
    enforces it on standard path (limit resolution + retrieval + char portion)."""
    global_rows = [("flags.budgets_enabled", True, "flags")]
    overrides = {CHAT: dict(OLD_SAVED)}

    async def body():
        lim = await fsp.resolve_factcheck_limits(CHAT)
        meta = lim.as_meta()
        assert meta["budgets_enabled"] is True
        assert meta["budget_source"] == "global"
        assert meta["base_seconds"] == 10.0
        assert meta["max_seconds"] == 45.0
        assert meta["refine_calls"] == 3
        assert meta["total_queries"] == 12
        assert meta["search_text_chars"] == 8000
        assert meta["page_size"] == 4
        assert meta["claim_portion"] == 8
        assert meta["primary_fetches"] == 2
        assert meta["excerpt_chars"] == 600
        assert dict(lim.sources)["limits.factcheck_max_queries_total"] == "chat"

        agg40 = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
        out40 = await fsp.run_retrieval(
            _plan_for(CHAT, 40, with_refine=True), aggregator=agg40,
            fetch_text=_offline_fetch)
        assert out40.budgets_enabled is True
        assert out40.queries_attempted == 12   # saved total cap 12 enforced
        assert out40.budget_exhausted is True

        agg4 = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
        out4 = await fsp.run_retrieval(
            _plan_for(CHAT, 4, with_refine=True), aggregator=agg4,
            fetch_text=_offline_fetch)
        refine4 = len([q for q in agg4.calls if "уточнение" in q])
        assert out4.queries_attempted == 7     # 4 base + saved refine cap 3
        assert refine4 == 3

        big = "\n\n".join(_anchored_block(i, filler=120) for i in range(1, 21))
        out_text = await fsp.run_retrieval(
            _anchored_plan(), aggregator=_Agg(big), limits=lim,
            refine_calls=0, fetch_text=_offline_fetch)
        assert out_text.search_text_truncated is True
        assert len(out_text.search_text) == 8000
        return {
            "scenario": "SAVED_OLD_ON_CONTROL",
            "chat_id": CHAT,
            "limits": meta,
            "run40": {
                "queries_attempted": out40.queries_attempted,
                "budget_exhausted": out40.budget_exhausted,
                "budget_seconds": out40.budget_seconds,
            },
            "run4": {
                "queries_attempted": out4.queries_attempted,
                "refine_queries": refine4,
            },
            "on_text": {
                "search_text_truncated": out_text.search_text_truncated,
                "search_text_chars": len(out_text.search_text),
                "portions": len(out_text.search_text_portions),
            },
        }
    return await _with_storage(global_rows, {CHAT: overrides[CHAT]}, body)


async def main():
    results = []
    prod_off = await scenario_prod_off()
    results.append(prod_off)
    assert prod_off["limits"]["base_seconds"] is None
    assert prod_off["run40"]["queries_attempted"] == 80
    assert prod_off["run40"]["refine_queries"] == 40
    assert prod_off["run40"]["budget_exhausted"] is False

    prod_on = await scenario_prod_on()
    results.append(prod_on)
    assert prod_on["limits"]["base_seconds"] == 120.0
    assert prod_on["limits"]["total_queries"] == 64
    assert prod_on["run40"]["queries_attempted"] == 64
    assert prod_on["run40"]["refine_queries"] == 24
    assert prod_on["run40"]["budget_seconds"] == 600.0
    assert prod_on["run40"]["budget_exhausted"] is True

    factory_on = await scenario_factory_on()
    results.append(factory_on)

    old_off_global = await scenario_old_saved_off("global")
    results.append(old_off_global)
    assert old_off_global["run40"]["queries_attempted"] == 80
    assert old_off_global["run40"]["refine_queries"] == 40
    assert old_off_global["run40"]["budget_exhausted"] is False

    old_off_chat = await scenario_old_saved_off("chat")
    results.append(old_off_chat)
    assert old_off_chat["run40"]["queries_attempted"] == 80
    assert old_off_chat["run40"]["refine_queries"] == 40
    assert old_off_chat["run40"]["budget_exhausted"] is False

    old_on = await scenario_old_saved_on()
    results.append(old_on)

    print(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True))
    print("RESULT: PASS", len(results), "scenarios")


if __name__ == "__main__":
    asyncio.run(main())
