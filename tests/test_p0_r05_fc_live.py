"""P0-R05-FC live runner (opt-in; real search/provider/model).

Run when standard product LLM + network configuration exists:
  ADMINBOT_P0_FC_LIVE_SEARCH=1 pytest -q tests/test_p0_r05_fc_live.py::test_live_search_boundary
  ADMINBOT_P0_FC_LIVE=1 pytest -q tests/test_p0_r05_fc_live.py::test_live_semantic_pipeline
No secrets are printed; no private chat is used.
"""
from __future__ import annotations

import asyncio
import os

import pytest

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services.factcheck_service import FactCheckService

CHAT = -100777
TARGET_TG = 7700
TRIGGER_TG = 7701
CLAIM = "AMD — производитель процессоров."


def _limits():
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="live", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, page_size=10,
        primary_fetches=2, excerpt_chars=1500)


@pytest.mark.skipif(os.environ.get("ADMINBOT_P0_FC_LIVE_SEARCH") != "1",
                    reason="set ADMINBOT_P0_FC_LIVE_SEARCH=1 for real search")
def test_live_search_boundary():
    agg = sa.SearchAggregator()
    trace = {}
    text = asyncio.run(agg.search(
        "AMD официальный сайт производитель процессоров", 2500, trace=trace))
    assert text.strip()
    assert trace.get("attempts")
    attempts = trace.get("attempts") or []
    assert any(a.get("outcome") == "ok" for a in attempts)


@pytest.mark.skipif(os.environ.get("ADMINBOT_P0_FC_LIVE") != "1",
                    reason="set ADMINBOT_P0_FC_LIVE=1 to spend real model calls")
def test_live_semantic_pipeline():
    from tests.support import virtual_semantic as vs
    if not vs.has_product_llm():
        pytest.skip("blocked: no product LLM configuration "
                    "(base_url/api_key/model) in this container")
    llm = vs.build_product_llm()
    svc = FactCheckService(sa.SearchAggregator(), llm)
    scope = asyncio.run(sem.analyze_scope(
        llm, material_text=CLAIM, request_text="", private_chat=False))
    assert scope.claims
    env = tf.TemporalClaimEnvelope(
        claim_id="live", chat_id=CHAT, target_tg_message_id=TARGET_TG,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=CLAIM, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1,
        semantic_scope=scope)
    run = asyncio.run(svc.check_claim_envelope(env))
    assert run.verdict is not None
    assert run.verdict.factual_verdict in (
        "supported", "refuted", "mixed", "insufficient_evidence")
    # mandatory real provider call happened in this run
    assert run.provider_calls
    assert run.search_status != "not_started"
