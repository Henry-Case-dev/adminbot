"""R05-FC — отдельный живой прогон реального поиска и модели.

Обычный pytest эти тесты пропускает. Для запуска на хосте с действующей
конфигурацией:
  ADMINBOT_R05_FC_LIVE_SEARCH=1 pytest tests/test_r05_fc_live.py -q
  ADMINBOT_R05_FC_LIVE=1 pytest tests/test_r05_fc_live.py -q

Первый тест проверяет только внешний поиск и открытие документов (без LLM),
раздельно сохраняя выдачу и результат fetch. Второй — полный контур с реальной
моделью. Секреты в тест/логи не выводятся; приватные чаты не используются.
"""
from __future__ import annotations

import asyncio
import os

import pytest

from services import factcheck_planner as fsp
from services import factcheck_suitability as fsg
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services.factcheck_service import FactCheckService

CHAT = -100777
TARGET_TG = 7700
TRIGGER_TG = 7701

POST = (
    "На Камчатке присяжные оправдали мать, заморившую девочку голодом\n\n"
    "44-летняя приемная мать почти год намеренно лишала еды 5-летнего "
    "ребенка с врожденным заболеванием легких и игнорировала рекомендации "
    "врачей.\n\n"
    "Присяжные три месяца изучали материалы дела об убийстве с особой "
    "жестокостью и решили, что преступления не было.\n\n"
    "Женщину оправдали. Нет слов."
)


def _plan():
    decision = fsg.evaluate_suitability(
        POST, None, None, explicit_request=True,
        target_ref={"chat_id": CHAT, "target_tg_message_id": TARGET_TG,
                    "trigger_tg_message_id": TRIGGER_TG})
    plan = fsp.build_retrieval_plan(decision, claim_text=POST)
    assert plan is not None and plan.queries
    return plan


def _env():
    return tf.TemporalClaimEnvelope(
        claim_id="r05-live", chat_id=CHAT, target_tg_message_id=TARGET_TG,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=POST, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1797800000)


@pytest.mark.skipif(
    os.environ.get("ADMINBOT_R05_FC_LIVE_SEARCH") != "1",
    reason="set ADMINBOT_R05_FC_LIVE_SEARCH=1 for real search/fetch")
def test_live_search_and_open_are_separate():
    plan = _plan()
    limits = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="test", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, page_size=20,
        primary_fetches=None, excerpt_chars=1500)
    outcome = asyncio.run(fsp.run_retrieval(
        plan, aggregator=sa.SearchAggregator(), limits=limits))
    assert outcome.queries_attempted > 0
    # выдача и открытие документов — отдельные наблюдаемые факты
    assert outcome.queries_used > 0
    assert outcome.refs_collected > 0, outcome
    opened = [(cov, ev) for cov in outcome.claims for ev in cov.evidence
              if ev.opened and not ev.snippet_only]
    assert opened, [(c.claim.claim_id, c.outcome, c.status_detail)
                    for c in outcome.claims]
    combined = " ".join(str(ev.passage or "") for _c, ev in opened).lower()
    # открыт полный текст статьи (не сырой HTML/скрипт и не только сниппет):
    # подтверждение оправдания + факты дела/квалификации/основания
    assert "оправд" in combined
    assert "105" in combined or "156" in combined
    assert any(needle in combined for needle in
               ("неустановлен", "особой жестокостью", "пресс-служб"))
    assert any(len(str(ev.passage or "")) > 400 for _c, ev in opened)
    assert "<script" not in combined and "servicepipe" not in combined
    assert outcome.fetch_errors >= 0


@pytest.mark.skipif(
    os.environ.get("ADMINBOT_R05_FC_LIVE") != "1",
    reason="set ADMINBOT_R05_FC_LIVE=1 to spend real model calls")
def test_live_full_search_and_model():
    from tests.support import virtual_semantic as vs
    if not vs.has_product_llm():
        pytest.skip("blocked: no effective product LLM configuration "
                    "(base_url/api_key/model) in this container")
    llm = vs.build_product_llm()
    plan = _plan()
    limits = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="test", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, page_size=20,
        primary_fetches=2, excerpt_chars=2000)
    retrieval = asyncio.run(fsp.run_retrieval(
        plan, aggregator=sa.SearchAggregator(), limits=limits))
    service = FactCheckService(sa.SearchAggregator(), llm)
    run = asyncio.run(service.check_claim_envelope(_env(), retrieval=retrieval))
    assert run.verdict is not None
    assert run.verdict.factual_verdict in (
        "supported", "refuted", "mixed", "insufficient_evidence")
    assert isinstance(run.verdict_text, str) and run.verdict_text.strip()
