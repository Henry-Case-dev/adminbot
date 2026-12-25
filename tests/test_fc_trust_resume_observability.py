"""FCT-901/902/903/905 — наблюдаемость, трасса, счётчики и redaction.

Проверяется на реальных путях продукта:
* `FactCheckService.check_claim_envelope` → durable `claim_trace`
  (target → claim → query → candidate → passage → relation → evidence_id →
  part verdict → final verdict → Writer payload anchors → доставленный текст);
* агрегатор считает десять счётчиков/долей из реальных run/evidence/event
  сигналов, отсутствующий сигнал остаётся None;
* секреты маскируются на записи/чтении, приватный контекст и сырой rationale
  не попадают в durable строки, чувствительные запросы не уходят в поиск.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from types import SimpleNamespace

import pytest

import services.factcheck_orchestrator as orch
import services.factcheck_planner as fsp
import services.factcheck_semantics as sem
import services.model_capacity as mc
import services.temporal_factcheck as tf
from services import audit_redaction
from services.database import DatabaseService
from services.factcheck_service import FactCheckService

ANALYST = json.dumps({
    "factual_verdict": "supported",
    "temporal_status": "current",
    "evaluated_period": {"from": 1665277000, "to": 1665277000,
                         "precision": "day"},
    "reason": None,
    "parts": [],
}, ensure_ascii=False)
VALIDATOR = json.dumps({
    "agree": True, "corrected_factual_verdict": None,
    "corrected_temporal_status": None, "note": "ok",
}, ensure_ascii=False)
SUPPORT = "Подтверждающая выдержка о налоге 2022 года."


class TraceLLM:
    """Минимальный LLM-двойник стадий; пишет только то, что нужно трассе."""

    def __init__(self):
        self._chat_model = "test-model"
        self._base_url = "https://model.example/v1"
        self._fallback_model = "test-fallback"
        self._fallback_base_url = "https://fallback.example/v1"
        self.calls: list[tuple[str, str]] = []

    async def generate(self, messages, *, step="", **_kw):
        user = messages[-1]["content"]
        self.calls.append((step, user))
        if step == "semantic_scope_analyze":
            return json.dumps({
                "claims": [], "exclusions": [],
                "queries": [{"text": "проверка факта", "purpose": "base",
                             "public_safe": True}],
                "public_search_blocked": False,
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            return json.dumps({"assessments": [], "documents": []},
                              ensure_ascii=False)
        if step == "semantic_verify_writer":
            block = re.search(
                r"<answer_text>(.*?)</answer_text>", user, re.S)
            text = block.group(1) if block else ""
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{
                    "text": text, "claim_ids": ["c1"],
                    "evidence_ids": ["ev-1"],
                    "quotes": [{"evidence_id": "ev-1", "quote": SUPPORT}],
                }],
            }, ensure_ascii=False)
        if step in ("temporal_verdict", "temporal_fallback"):
            return ANALYST
        if step == "temporal_validator":
            return VALIDATOR
        if step == "temporal_verbalize":
            return "Проверка опирается на подтверждающую выдержку."
        return ""


def _pin_resolver(monkeypatch, window: int = 1_000_000):
    monkeypatch.setattr(
        mc, "resolve_evidence_window_tokens",
        lambda model=None, base_url=None: (window, "test_window"))


def _envelope(*, claim_text: str = "В 2022 году ввели новый налог",
              chat_id: int = -100777):
    return tf.TemporalClaimEnvelope(
        claim_id="tcl-resume", chat_id=chat_id,
        target_tg_message_id=10, target_revision=1,
        target_content_hash="h1", trigger_tg_message_id=11,
        claim_text=claim_text, claim_span=None, source_type="text",
        attribution={"author": "A"}, origin_type="channel",
        origin_sender_user_id=None, origin_chat_id=-777,
        origin_display_name="A", repost_received_at=1760000000,
        original_published_at=1665277000,
        original_published_precision="day", claim_period_from=None,
        claim_period_to=None, claim_period_precision=None,
        date_source="telegram_origin", date_precision="day",
        date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1760000000)


def _outcome(*, support: str = SUPPORT):
    ref = orch.EvidenceRef(
        evidence_id="ev-1", url="https://source1.example/page",
        support=support, source_kind="secondary",
        published_at=1665277000, claims=("c1",))
    unit = fsp.ClaimUnit(
        claim_id="c1", text="В 2022 году ввели новый налог",
        claim_type=fsp.CLAIM_TYPE_FACT)
    evidence = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url=ref.url,
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="test",
        strength="direct", opened=True, passage=support[:120])
    query = {
        "text": "новый налог 2022", "intent": "entity_check",
        "purpose": "base", "provider": "fake", "outcome": "ok",
        "cause": "", "latency_ms": 12.5,
        "attempts": [{"provider": "fake", "outcome": "ok", "reason": ""}],
    }
    coverage = fsp.ClaimCoverage(
        claim=unit, search_status=fsp.CLAIM_SEARCH_SEARCHED,
        status_detail=fsp.CLAIM_STATUS_PARTIAL,
        outcome=fsp.CLAIM_OUTCOME_PARTIAL, evidence=(evidence,),
        citation_ids=("ev-1",), queries_count=1, candidates=1, opened=1,
        provider_status=("fake:ok",), queries=(query,))
    doc = sem.build_evidence_document(
        "doc-1", url=ref.url, support=support, opened=True,
        title="Title")
    assessment = sem.PassageAssessment(
        claim_id="c1", doc_id="doc-1", part_id="part-1",
        relation="support", rationale="PRIVATE-RATIONALE-SENTINEL",
        quote=SUPPORT, source_dates="2022", assertion_type="report_fact")
    text = "фрагмент выдачи " * 50
    return fsp.RetrievalOutcome(
        evidence_map=orch.EvidenceMap(
            refs=(ref,), allowlist=("ev-1",)),
        search_text=text, queries_attempted=1, queries_used=1,
        refs_collected=1, fetch_errors=0, budget_exhausted=False,
        provider_failures=0, empty_results=0, irrelevant_results=0,
        claims=(coverage,), stop_reason="sufficient_evidence",
        search_text_portions=(text,), search_text_total_chars=len(text),
        provider_calls=({"provider": "fake", "outcome": "ok",
                         "reason": "ok", "query": "новый налог 2022",
                         "latency_ms": 12.5},),
        documents=(doc,), assessments=(assessment,),
        search_status="provider_ok")


def _find_stage(trace, name: str):
    for item in trace or ():
        if isinstance(item, dict) and item.get("stage") == name:
            return item
    return None


@pytest.mark.asyncio
async def test_real_envelope_emits_durable_claim_trace_chain(monkeypatch,
                                                             tmp_path):
    _pin_resolver(monkeypatch)
    env = _envelope()
    outcome = _outcome()
    llm = TraceLLM()
    service = FactCheckService(aggregator=None, llm=llm)
    run = await service.check_claim_envelope(
        env, chat_context="PRIVATE-CHAT-CONTEXT-SENTINEL",
        retrieval=outcome, run_id="corr-trace")

    trace = list(run.stage_trace)
    ct = _find_stage(trace, "claim_trace")
    assert ct is not None, [i.get("stage") for i in trace]

    # Сырой текст/промпты/приватный контекст в трассу не попадают.
    serialized = json.dumps(ct, ensure_ascii=False)
    assert env.claim_text not in serialized
    assert "PRIVATE-CHAT-CONTEXT-SENTINEL" not in serialized
    assert "PRIVATE-RATIONALE-SENTINEL" not in serialized

    # target → claim
    assert ct["target"]["chat_id"] == env.chat_id
    assert ct["target"]["target_tg_message_id"] == 10
    assert ct["target"]["claim_digest"] == hashlib.sha256(
        env.claim_text.encode("utf-8")).hexdigest()
    assert ct["target"]["claim_chars"] == len(env.claim_text)
    assert ct["target"]["source_type"] == "text"

    # claim → query → candidate → fetched passage → semantic relation
    assert len(ct["claims"]) == 1
    claim = ct["claims"][0]
    assert claim["claim_id"] == "c1"
    assert claim["claim_digest"] == hashlib.sha256(
        "В 2022 году ввели новый налог".encode("utf-8")).hexdigest()
    assert claim["queries"][0]["text"] == "новый налог 2022"
    assert claim["queries"][0]["provider"] == "fake"
    assert claim["queries"][0]["outcome"] == "ok"
    assert claim["queries"][0]["latency_ms"] == 12.5
    assert claim["provider_status"] == ["fake:ok"]
    assert claim["candidates"][0]["doc_id"] == "doc-1"
    assert claim["candidates"][0]["url"] == "https://source1.example/page"
    assert claim["candidates"][0]["opened"] is True
    assert claim["fetched_passages"][0]["evidence_id"] == "ev-1"
    assert claim["fetched_passages"][0]["doc_id"] == "doc-1"
    assert claim["fetched_passages"][0]["opened"] is True
    assert claim["fetched_passages"][0]["strength"] == "direct"
    assert claim["fetched_passages"][0]["passage_digest"] == \
        hashlib.sha256(SUPPORT.encode("utf-8")).hexdigest()
    assert claim["fetched_passages"][0]["passage_chars"] == len(SUPPORT)
    rel = claim["semantic_relations"][0]
    assert rel["relation"] == "support"
    assert rel["doc_id"] == "doc-1"
    assert rel["rationale_digest"] == hashlib.sha256(
        "PRIVATE-RATIONALE-SENTINEL".encode("utf-8")).hexdigest()
    assert rel["rationale_chars"] == len("PRIVATE-RATIONALE-SENTINEL")
    # part verdict
    assert claim["part_verdict"]["status_detail"] == \
        fsp.CLAIM_STATUS_PARTIAL
    assert claim["part_verdict"]["claim_outcome"] == \
        fsp.CLAIM_OUTCOME_PARTIAL

    # final verdict + Writer payload anchors + delivered text digest
    assert ct["final_verdict"]["factual_verdict"] == \
        run.verdict.factual_verdict
    assert ct["final_verdict"]["temporal_status"] == \
        run.verdict.temporal_status
    writer = ct["writer"]
    assert len(writer["payload_digest"]) == 64
    assert writer["payload_chars"] > 0
    assert "c1" in writer["payload_anchors"]["claim_ids"]
    assert "ev-1" in writer["payload_anchors"]["evidence_ids"]
    assert writer["payload_anchors"]["evidence_count"] == 1
    assert writer["verdict_text_digest"] == hashlib.sha256(
        run.verdict_text.encode("utf-8")).hexdigest()
    assert writer["verdict_text_chars"] == len(run.verdict_text)

    # Durable run/evidence + deliver stage с digest реально отправленного.
    db = DatabaseService(str(tmp_path / "trace.db"))
    await db.initialize()
    try:
        run_id = await tf.record_temporal_run(
            db, run, scope=f"chat:{env.chat_id}",
            correlation_id="corr-trace")
        assert run_id
        sent_text = "Фактически отправленный текст ответа."
        assert await tf.record_delivery_stage(
            db, correlation_id="corr-trace", sent_text=sent_text)
        stored = await db.get_factcheck_run(run_id)
        stored_trace = json.loads(stored["stage_trace"])
        stored_ct = _find_stage(stored_trace, "claim_trace")
        assert stored_ct is not None
        assert stored_ct["claims"][0]["claim_id"] == "c1"
        assert stored_ct["claims"][0]["semantic_relations"][0][
            "relation"] == "support"
        assert stored_ct["writer"]["payload_digest"] == \
            writer["payload_digest"]
        deliver = _find_stage(stored_trace, "deliver")
        assert deliver["outcome"] == "success"
        assert deliver["sent"]["text_digest"] == hashlib.sha256(
            sent_text.encode("utf-8")).hexdigest()
        assert deliver["sent"]["chars"] == len(sent_text)
        assert sent_text not in stored["stage_trace"]
        evidence = await db.get_factcheck_evidence(run_id)
        assert evidence and evidence[0]["evidence_id"] == "ev-1"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_aggregate_counters_from_real_run_signals():
    runs = [
        {
            "run_id": "r1", "correlation_id": "c1", "fallback_used": 1,
            "stage_trace": json.dumps([
                {"stage": "verdict", "outcome": "corrected"},
                {"stage": "provider_calls", "outcome": "success",
                 "calls": [
                     {"provider": "fake", "outcome": "ok",
                      "reason": "ok", "query": "q1", "latency_ms": 10},
                     {"provider": "fake", "outcome": "error",
                      "reason": "provider_timeout", "query": "q2"},
                 ]},
                {"stage": "claim_trace", "outcome": "success",
                 "claims": [{
                     "claim_id": "c1",
                     "queries": [{"text": "q1", "latency_ms": 100}],
                     "semantic_relations": [
                         {"relation": "support"},
                         {"relation": "refute"}],
                 }],
                 "writer": {"accepted_blocks": 1, "rejected": False}},
            ]),
        },
        {
            "run_id": "r2", "correlation_id": "c2", "fallback_used": 0,
            "stage_trace": json.dumps([
                {"stage": "verdict", "outcome": "validated"},
                {"stage": "claim_trace", "outcome": "success",
                 "claims": [{
                     "claim_id": "c2",
                     "queries": [{"text": "q3", "latency_ms": 300}],
                     "semantic_relations": [],
                 }],
                 "writer": {"accepted_blocks": 0, "rejected": True}},
            ]),
        },
    ]
    evidence_rows = [
        {"run_id": "r1", "opened": 0, "published_at": None},
        {"run_id": "r2", "opened": 1, "published_at": 123},
    ]
    events = [
        {"event_name": "factcheck_claims", "pipeline_run_id": "c1",
         "entity_ids": json.dumps({
             "total_claims": 3, "claims_searched": 2,
             "off_topic_sources_dropped": 2,
             "stale_sources_dropped": 1,
             "queries_attempted": 5, "queries_used": 4,
             "budget_exhausted": False,
             "claims_unchecked_due_to_budget": 0,
             "provider_timeouts": 1, "rate_limits": 0,
             "source_unreadable": 1, "source_extract_failed": 1,
             "media_partial": 1,
             "claims": [{
                 "claim_id": "c1", "status_detail": "provider_timeout",
                 "outcome": "partial", "reason_code": "provider_timeout",
                 "queries_count": 2, "candidates": 3, "opened": 1,
                 "roles": {"supports": 1}, "citation_ids": ["ev-1"],
                 "providers": ["fake:ok"],
             }],
         })},
        {"event_name": "factcheck_claims", "pipeline_run_id": "c2",
         "entity_ids": json.dumps({
             "total_claims": 1, "claims_searched": 0,
             "off_topic_sources_dropped": 0,
             "stale_sources_dropped": 0,
             "queries_attempted": 1, "queries_used": 1,
             "budget_exhausted": True,
             "claims_unchecked_due_to_budget": 1,
             "provider_timeouts": 0, "rate_limits": 0,
             "source_unreadable": 0, "source_extract_failed": 0,
             "media_partial": 0, "claims": [],
         })},
    ]
    stage_rows = [
        {"trace_id": "c1", "duration_ms": 50,
         "usage_json": json.dumps(
             {"usage": {"input_tokens": 10, "output_tokens": 5}})},
        {"trace_id": "c2", "duration_ms": 40,
         "usage_json": json.dumps(
             {"usage": {"input_tokens": 7, "output_tokens": 3}})},
    ]

    result = tf.aggregate_factcheck_snapshots(
        runs, evidence_rows, events, stage_rows=stage_rows)
    counters = result["counters"]
    shares = result["shares"]

    assert counters["off_topic"] == 2
    assert shares["off_topic"] == pytest.approx(0.5)
    assert counters["snippet_only"] == 1
    assert shares["snippet_only"] == pytest.approx(0.5)
    assert counters["date_unknown"] == 1
    assert shares["date_unknown"] == pytest.approx(0.5)
    assert counters["source_unreadable"] == 2
    assert shares["source_unreadable"] == pytest.approx(0.5)
    assert counters["budget_exhausted"] == 1
    assert shares["budget_exhausted"] == pytest.approx(0.5)
    assert counters["provider_failed"] == 1
    assert shares["provider_failed"] == pytest.approx(0.5)
    assert counters["media_partial"] == 1
    assert shares["media_partial"] == pytest.approx(0.5)
    assert counters["verdict_mismatch"] == 1
    assert shares["verdict_mismatch"] == pytest.approx(0.5)
    assert counters["fallback"] == 1
    assert shares["fallback"] == pytest.approx(0.5)
    # нет реального сигнала — честно None, не выдуманный ноль
    assert counters["entity_collision"] is None
    assert shares["entity_collision"] is None

    cov = result["coverage"]
    assert cov["total_claims"] == 4
    assert cov["extracted_claims"] == 4
    assert cov["checked_claims"] == 2
    assert cov["unchecked_claims"] == 2
    assert cov["queries_attempted"] == 6
    assert cov["queries_used"] == 5
    assert cov["off_topic_sources_dropped"] == 2
    assert cov["media_partial"] == 1
    assert result["claim_rows"][0]["claim_id"] == "c1"
    assert result["claim_rows"][0]["reason_code"] == "provider_timeout"
    assert result["pages"] == {
        "evidence_rows": 2, "known_opened": 2, "opened": 1,
        "unopened": 1, "opened_unknown": 0}
    assert result["provider_stats"]["calls"] == 2
    assert result["provider_stats"]["by_provider"] == {"fake": 2}
    assert result["provider_stats"]["failure_reasons"] == {
        "provider_timeout": 1}
    assert result["evidence_decisions"]["relations"] == {
        "support": 1, "refute": 1}
    assert result["evidence_decisions"]["roles"] == {"supports": 1}
    assert result["evidence_decisions"]["part_reasons"] == {
        "provider_timeout": 1}
    assert result["evidence_decisions"]["accepted_blocks"] == 1
    assert result["evidence_decisions"]["rejected_writer_runs"] == 1
    assert result["latency"]["samples"] == 5
    assert result["latency"]["avg_ms"] == pytest.approx(100)
    assert result["latency"]["median_ms"] == pytest.approx(50)
    assert result["latency"]["max_ms"] == pytest.approx(300)
    assert result["model_usage"] == {
        "calls": 2, "input": 17, "output": 8, "total": 25}


def test_aggregate_absent_signals_stay_none():
    result = tf.aggregate_factcheck_snapshots([
        {"run_id": "r1", "correlation_id": "c1", "stage_trace": None}])
    assert result["runs"] == 1
    for key in ("off_topic", "snippet_only", "date_unknown",
                "source_unreadable", "budget_exhausted",
                "provider_failed", "entity_collision", "media_partial",
                "verdict_mismatch", "fallback"):
        assert result["counters"][key] is None, key
        assert result["shares"][key] is None, key
    assert all(value is None for value in result["coverage"].values())
    assert result["claim_rows"] is None
    assert result["pages"] is None
    assert result["provider_stats"] is None
    assert result["evidence_decisions"] is None
    assert result["latency"] is None
    assert result["model_usage"] is None


@pytest.mark.asyncio
async def test_summarize_reads_stage_usage_from_mca_events(tmp_path):
    db = DatabaseService(str(tmp_path / "agg_events.db"))
    await db.initialize()
    try:
        await db.db.execute(
            "INSERT INTO mca_factcheck_runs (run_id, correlation_id, "
            "access_scope, created_at, stage_trace) VALUES (?,?,?,?,?)",
            ("r1", "corr-1", "chat:1", 1000,
             json.dumps([{"stage": "verdict", "outcome": "success"}])))
        await db.db.execute(
            "INSERT INTO mca_events (ts, level, event_name, outcome, "
            "trace_id, duration_ms, usage_json) VALUES (?,?,?,?,?,?,?)",
            (1000, "INFO", "temporal_verbalize", "success", "corr-1", 120,
             json.dumps({"usage": {"input_tokens": 7,
                                   "output_tokens": 3}})))
        await db.db.commit()
        result = await tf.summarize_factcheck_aggregates(db, limit=10)
        assert result["model_usage"] == {
            "calls": 1, "input": 7, "output": 3, "total": 10}
        assert result["latency"]["samples"] == 1
        assert result["latency"]["avg_ms"] == pytest.approx(120)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_storage_masks_secrets_and_keeps_only_anchors(
        monkeypatch, tmp_path):
    _pin_resolver(monkeypatch)
    secret_key = "sk-TESTSECRET1234567890"
    secret_pair = "api_key=SUPERSECRETVALUE"
    env = _envelope(
        claim_text=f"Налог введён. {secret_key} {secret_pair}")
    # Реальная envelope-трасса с приватным rationale и секретом в выдержке.
    support = f"Выдержка содержит {secret_key} и {secret_pair}."
    outcome = _outcome(support=support)
    llm = TraceLLM()
    service = FactCheckService(aggregator=None, llm=llm)
    run = await service.check_claim_envelope(
        env, chat_context="PRIVATE-CHAT-CONTEXT-SENTINEL",
        retrieval=outcome, run_id="corr-secret")

    db = DatabaseService(str(tmp_path / "secret.db"))
    await db.initialize()
    try:
        run_id = await tf.record_temporal_run(
            db, run, scope="chat:1", correlation_id="corr-secret")
        assert run_id
        await tf.record_delivery_stage(
            db, correlation_id="corr-secret", sent_text=run.verdict_text)
        rows = []
        for table in ("mca_factcheck_runs", "mca_factcheck_evidence"):
            cur = await db.db.execute(f"SELECT * FROM {table}")
            for row in await cur.fetchall():
                rows.append(dict(row))
        raw = json.dumps(rows, ensure_ascii=False)
        assert secret_key not in raw
        assert "SUPERSECRETVALUE" not in raw
        assert "PRIVATE-CHAT-CONTEXT-SENTINEL" not in raw
        assert "PRIVATE-RATIONALE-SENTINEL" not in raw
        # якоря/digest остались для аудита
        stored_run = await db.get_factcheck_run(run_id)
        trace = json.loads(stored_run["stage_trace"])
        ct = _find_stage(trace, "claim_trace")
        assert ct is not None
        assert ct["target"]["claim_digest"] == hashlib.sha256(
            env.claim_text.encode("utf-8")).hexdigest()
        assert ct["claims"][0]["semantic_relations"][0][
            "rationale_digest"] == hashlib.sha256(
            "PRIVATE-RATIONALE-SENTINEL".encode("utf-8")).hexdigest()
        ev = await db.get_factcheck_evidence(run_id)
        assert ev and ev[0]["evidence_id"] == "ev-1"
    finally:
        await db.close()

    # Формальная граница внешнего поиска: секрет/непубличный запрос не уходит.
    safe = {"text": "новый налог 2022", "purpose": "base",
            "public_safe": True}
    secret_q = {"text": f"проверка {secret_pair}", "purpose": "base",
                "public_safe": True}
    private_q = {"text": "личное сообщение", "purpose": "base",
                 "public_safe": False}
    scope = sem.SemanticScope(
        source_fragments=(),
        claims=(sem.SemanticClaim("c1", "В 2022 году ввели новый налог"),),
        exclusions=(),
        queries=tuple(
            sem.ScopeQuery(text=q["text"], purpose=q["purpose"],
                           public_safe=q["public_safe"])
            for q in (safe, secret_q, private_q)))
    env_with_scope = dataclasses.replace(
        _envelope(claim_text="В 2022 году ввели новый налог"),
        semantic_scope=scope)
    queries = tf.search_queries_for((), env_with_scope)
    assert queries == ["новый налог 2022"]
    plan = fsp.build_retrieval_plan(
        SimpleNamespace(scope="web", claim_items=()),
        claim_text="В 2022 году ввели новый налог",
        semantic_scope=scope)
    assert plan is not None
    planned = [q.text for q in plan.queries]
    assert planned == ["новый налог 2022"]
    assert all("SUPERSECRETVALUE" not in q for q in planned)
    assert audit_redaction.contains_secret(secret_q["text"]) is True
    assert audit_redaction.contains_secret("обычный запрос") is False
    assert "SUPERSECRETVALUE" not in audit_redaction.mask_text(
        f"ключ {secret_pair}")
