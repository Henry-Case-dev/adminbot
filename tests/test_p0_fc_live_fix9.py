"""P0 live-fix9 regressions: HTTP/challenge opening policy, caveated verdict
consistency, exact-date official URL coverage, media text path and
validator/provenance top consistency.

Synthetic neutral inputs only (no scenario-specific entities/values).
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import safe_fetch
from services import temporal_factcheck as tf


def _env(text: str):
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=-100777, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)


def _cov(claim, *, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
         evidence_id="ev-1", role="supports"):
    ev = fsp.ClaimEvidence(
        claim_id=claim.claim_id, evidence_id=evidence_id,
        url="https://official.example/data", role=role,
        strength="direct", opened=True, passage="Официальная таблица.",
        basis=("model:support",), snippet_only=False, independent=True,
        published_at_source="page", date_status="known")
    cite = (evidence_id,) if role in ("supports", "contradicts", "qualifies") \
        else ()
    return fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail={
            fsp.CLAIM_OUTCOME_CONFIRMED: fsp.CLAIM_STATUS_VERIFIED,
            fsp.CLAIM_OUTCOME_REFUTED: fsp.CLAIM_STATUS_REFUTED,
            fsp.CLAIM_OUTCOME_PARTIAL: fsp.CLAIM_STATUS_PARTIAL,
            fsp.CLAIM_OUTCOME_INSUFFICIENT: fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        }.get(outcome, fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES),
        outcome=outcome, evidence=(ev,), citation_ids=cite,
        gap_note=("источники не подтверждают этот пункт"
                  if outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT else ""))


def _render(verdict, parts=(), claims=()):
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict=verdict.factual_verdict,
        temporal_status=verdict.temporal_status,
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=tuple(claims), parts=tuple(parts),
        uncertainty=dict(verdict.uncertainty or {}))
    return fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)


# ── A1: HTTP 403/404/challenge/empty shells never opened evidence ───────────

def test_http_200_error_text_is_passed_to_semantic_assessment():
    async def fake_fetch(url, **kw):
        return safe_fetch.SafeFetchText("404 Not Found", status_code=200)

    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", fetch_text=fake_fetch, meta=meta))
    assert ref is not None and "404 Not Found" in ref.support
    assert meta.get("failure") == ""


def test_http_403_never_opened_and_skips_cloud_fallback(monkeypatch):
    from services import web_content_extractor as wce
    calls = []

    class FakeExtractor:
        async def extract_cloud(self, url, **kw):
            calls.append(url)
            return type("Doc", (), {"text": "real text " * 20,
                                    "provider": "tavily",
                                    "total_chars": 200})()

        async def close(self):
            pass

    async def fake_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText("403 Forbidden\n\nnginx",
                                        status_code=403)

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)
    monkeypatch.setattr(wce, "WebContentExtractor", FakeExtractor)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", meta=meta))
    assert ref is None
    assert meta.get("failure_code") == "http_403"
    assert meta.get("http_status") == 403
    assert calls == []


def test_nonempty_200_text_opens_and_empty_body_fails(monkeypatch):
    from services import web_content_extractor as wce
    for body, should_open in (("403 Forbidden\n\nnginx", True),
                              ("Document", True),
                              ("Checking your browser before accessing example.test", True),
                              ("", False)):
        async def fake_fetch(self, url, body=body, **kw):
            return safe_fetch.SafeFetchText(body, status_code=200)
        monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)

        class FakeExtractor:
            async def extract_cloud(self, url, **kw):
                return type("Doc", (), {"text": body, "provider": "tavily",
                                        "total_chars": len(body)})()

            async def close(self):
                pass

        monkeypatch.setattr(wce, "WebContentExtractor", FakeExtractor)
        meta = {}
        ref = asyncio.run(fsp.fetch_primary_evidence(
            "https://official.example/doc", meta=meta))
        if should_open:
            assert ref is not None and ref.support == body
        else:
            assert ref is None and meta.get("failure_code")


def test_cloud_extraction_passes_nonempty_content_and_falls_back_on_empty(
        monkeypatch):
    from services import web_content_extractor as wce
    extractor = wce.WebContentExtractor(
        tavily_api_key="k", exa_api_key="k")

    async def allow(url, *, trusted=False):
        return safe_fetch.GuardedTarget(
            url=str(url), host="official.example", port=443,
            scheme="https", resolved=("93.184.216.34",))

    async def challenge(url):
        return ("403 Forbidden\n\nnginx", (), "", "")

    async def empty(url):
        return ("", (), "", "")

    async def good(url):
        return ("Официальная таблица: значение 12.", (), "", "")

    monkeypatch.setattr(safe_fetch, "aguarded_target", allow)
    monkeypatch.setattr(extractor, "_extract_tavily", challenge)
    monkeypatch.setattr(extractor, "_extract_exa", good)
    doc = asyncio.run(extractor.extract_cloud("https://official.example/doc"))
    assert doc.provider == "tavily" and "403" in doc.text
    monkeypatch.setattr(extractor, "_extract_tavily", empty)
    doc2 = asyncio.run(extractor.extract_cloud("https://official.example/doc"))
    assert doc2.provider == "exa" and "12" in doc2.text


# ── A5: caveated cautious model verdict not escalated to supported ──────────

def test_caveated_refuted_or_mixed_part_not_escalated_to_supported():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Объект исключили из состава.")
    c2 = fsp.ClaimUnit(claim_id="c2", text="После этого он не участник.")
    covs = (_cov(c1), _cov(c2))
    payload = {
        "factual_verdict": "mixed", "temporal_status": "current",
        "evaluated_period": {}, "evidence_refs": ["ev-1"],
        "uncertainty": {"summary": "Формулировка части c1 неточна: речь о "
                                    "классификации, а не о физическом "
                                    "исключении из состава."},
        "parts": [
            {"part_id": "c1", "factual_verdict": "refuted",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "factual_verdict": "supported",
             "evidence_refs": ["ev-1"]},
        ],
    }
    model = tf.verdict_from_payload(
        payload, _env("Объект исключили из состава. После этого он не участник."),
        allowed_refs={"ev-1"})
    merged = fsvc.merge_claim_coverage(model, covs, ())
    by_id = {str(p.get("claim_id")): p for p in merged.parts}
    assert by_id["c1"]["factual_verdict"] == "insufficient_evidence"
    assert by_id["c1"]["factual_verdict"] != "supported"
    assert merged.factual_verdict != "supported"
    assert merged.factual_verdict != "refuted"
    out = _render(merged, merged.parts, covs)
    assert "Объект исключили из состава." in out
    assert "— не подтверждается" not in out
    # Same structural result without a summary text produces the same limit.
    payload_no_summary = json.loads(json.dumps(payload))
    payload_no_summary["uncertainty"] = {}
    model2 = tf.verdict_from_payload(
        payload_no_summary,
        _env("Объект исключили из состава. После этого он не участник."),
        allowed_refs={"ev-1"})
    merged2 = fsvc.merge_claim_coverage(model2, covs, ())
    by_id2 = {str(p.get("claim_id")): p for p in merged2.parts}
    assert by_id2["c1"]["factual_verdict"] == "insufficient_evidence"


def test_caveated_insufficient_part_not_escalated_by_confirmed_coverage():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Показатель равен 12 единицам.")
    cov = _cov(c1, outcome=fsp.CLAIM_OUTCOME_CONFIRMED)
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "uncertainty": {"summary": "В выдержке нет нужного периода."},
        "parts": [{"part_id": "c1",
                   "factual_verdict": "insufficient_evidence"}],
    }, _env(c1.text), allowed_refs={"ev-1"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"


# ── A7/A11: cautious uncertainty vs refuted, exact-date official URL ────────

def test_caveated_insufficient_part_not_escalated_by_refuted_coverage():
    c1 = fsp.ClaimUnit(
        claim_id="c1",
        text="Ставка на 14 марта 2044 года равна 12 единицам.")
    cov = _cov(c1, outcome=fsp.CLAIM_OUTCOME_REFUTED, role="contradicts")
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "uncertainty": {"summary": "Нет значения на указанную дату, "
                                    "сравнение установить нельзя."},
        "parts": [{"part_id": "c1",
                   "factual_verdict": "insufficient_evidence"}],
    }, _env(c1.text), allowed_refs={"ev-1"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"
    out = _render(merged, merged.parts, (cov,))
    assert "Не подтверждается" not in out
    assert "— не подтверждается" not in out
    assert "данных недостаточно" in out


def test_official_date_variant_url_opens_exact_date_table():
    claim = sem.SemanticClaim(
        "c1", "Официальная ставка на 14 марта 2044 года равна 12 единицам.")
    scope = sem.SemanticScope(
        (), (claim,), (),
        (sem.ScopeQuery(
            "официальная ставка 14.03.2044", "base", True, ("c1",),
            "official.example"),))
    class D:
        scope = "web"
        claim_items = []
        target_ref = {"chat_id": -100777, "target_tg_message_id": 1}
        items = []
        evidence_budget_chars = None
        max_queries = None
        budgets_enabled = False
    plan = fsp.build_retrieval_plan(
        D(), claim_text=claim.text, semantic_scope=scope)
    assert plan is not None and plan.queries
    assert "site:official.example" in plan.queries[0].text

    class Agg:
        async def search(self, query, max_symbols=None, **kw):
            return ("Официальная ставка 14.03.2044\n"
                    "Официальная ставка на 14 марта 2044 года равна 12 единицам.\n"
                    "https://official.example/table?to=12.03.2044")

    fetched = []

    async def fetch(url, **kw):
        fetched.append(str(url))
        return ("<html><body><p>Официальная таблица: с 12.03.2044 "
                "ставка равна 15 единицам. Документ содержит соседнюю дату "
                "и пояснение к ней.</p></body></html>")

    limits = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, primary_fetches=None,
        excerpt_chars=None)
    out = asyncio.run(fsp.run_retrieval(
        plan, aggregator=Agg(), fetch_text=fetch, limits=limits,
        semantic_assessor=None))
    assert fetched == ["https://official.example/table?to=12.03.2044"]
    assert out.evidence_map is not None
    ref = out.evidence_map.refs[0]
    assert ref.url == "https://official.example/table?to=12.03.2044"
    assert "15 единицам" in ref.support


# ── A11: unverified media text path keeps explicit missing-OCR caveat ──────

def test_unverified_media_path_uses_grounded_table_values_and_ocr_caveat():
    c1 = fsp.ClaimUnit(claim_id="c1",
                       text="Подпись приписывает значение не той валюте.")
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1",
        url="https://official.example/table?to=14.03.2044",
        role="contradicts", strength="direct", opened=True,
        passage="Официальная таблица: 12 единиц — валюта A, 18 — валюта B.",
        basis=("model:refute",), snippet_only=False, independent=True)
    cov = fsp.ClaimCoverage(
        claim=c1, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_REFUTED,
        outcome=fsp.CLAIM_OUTCOME_REFUTED, evidence=(ev,),
        citation_ids=("ev-1",))
    note = ("На изображении мог быть текст, но распознавание ещё не готово "
            "— проверен только текст публикации.")
    part = {
        "part_id": "c1", "claim_id": "c1",
        "text": "В таблице 12 единиц — валюта A, 18 — валюта B; "
                "подпись приписывает 18 не той валюте.",
        "factual_verdict": "refuted", "evidence_refs": ["ev-1"],
        "unverified_media": True, "media_note": note,
    }
    ref = orch.EvidenceRef("ev-1", ev.url, ev.passage,
                           source_kind="primary")
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="refuted", temporal_status="current",
        evaluated_period={},
        evidence=orch.EvidenceMap(refs=(ref,), allowlist=("ev-1",)),
        claims=(cov,), parts=(part,), uncertainty={})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert out.count(note) == 1
    assert "12 единиц" in out and "18" in out
    assert "https://official.example/table?to=14.03.2044" in out
    assert "распознано" not in out


# ── A13: validator cannot manufacture positive part/top without evidence ────

def test_validator_positive_part_and_top_clamped_by_merged_parts():
    claims = tuple(
        fsp.ClaimUnit(claim_id=f"c{i}", text=f"Тезис {i}.")
        for i in (1, 2, 3, 4))
    covs = tuple(
        _cov(cl, outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT, role="background")
        for cl in claims)
    env = _env("Тезис 1. Тезис 2. Тезис 3. Тезис 4.")
    draft = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "parts": [{"part_id": cl.claim_id,
                   "factual_verdict": "insufficient_evidence"}
                  for cl in claims],
    }, env)
    corrected, applied = tf.apply_validator(
        draft, {"agree": False,
                "corrected_factual_verdict": "supported",
                "corrected_parts": [{"part_id": "c4",
                                     "factual_verdict": "supported"}],
                "note": "internal"}, env)
    assert applied
    merged = fsvc.merge_claim_coverage(corrected, covs, ())
    assert merged.factual_verdict == "insufficient_evidence"
    by_id = {str(p.get("claim_id")): p for p in merged.parts}
    assert by_id["c4"]["factual_verdict"] == "insufficient_evidence"
    out = _render(merged, merged.parts, covs)
    assert not out.startswith("Подтверждается")
    assert "— подтверждается" not in out
    assert out.count("Тезис 4.") == 1


def test_reprint_chain_caveat_does_not_confirm_independence_part():
    claims = tuple(
        fsp.ClaimUnit(claim_id=f"c{i}", text=f"Публикация {i}.")
        for i in (1, 2))
    # all three evidence rows share a single origin chain: only one independent
    evs = tuple(
        fsp.ClaimEvidence(
            claim_id="c2", evidence_id=f"ev-{i}",
            url=f"https://news.example/{i}", role="supports",
            strength="direct", opened=True,
            passage="Есть три независимых подтверждения.",
            basis=("model:support",), snippet_only=False,
            independence_group="c:same-origin", independent=(i == 1))
        for i in (1, 2, 3))
    cov = (
        _cov(claims[0], outcome=fsp.CLAIM_OUTCOME_CONFIRMED),
        fsp.ClaimCoverage(
            claim=claims[1], search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
            status_detail=fsp.CLAIM_STATUS_VERIFIED,
            outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=evs,
            citation_ids=("ev-1", "ev-2", "ev-3")),
    )
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "uncertainty": {"summary": "Публикации воспроизводят один источник, "
                                    "независимость не установлена."},
        "parts": [
            {"part_id": "c1", "factual_verdict": "supported"},
            {"part_id": "c2", "factual_verdict": "insufficient_evidence"},
        ],
    }, _env("Публикация 1. Публикация 2."), allowed_refs={"ev-1", "ev-2",
                                                          "ev-3"})
    merged = fsvc.merge_claim_coverage(model, cov, ())
    by_id = {str(p.get("claim_id")): p for p in merged.parts}
    assert by_id["c2"]["factual_verdict"] == "insufficient_evidence"
    out = _render(merged, merged.parts, cov)
    assert "Публикация 2. — подтверждается" not in out


# ── residual/fallback cleanup ────────────────────────────────────────────────

def test_verified_writer_block_suppresses_generic_residual_bullet():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Основной тезис.")
    c2 = fsp.ClaimUnit(
        claim_id="c2", text="Контекстная атрибуция.",
        provenance=(("source", "user_request"),))
    cov1 = fsp.ClaimCoverage(
        claim=c1, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED)
    cov2 = fsp.ClaimCoverage(
        claim=c2, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov1, cov2),
        parts=({"part_id": "c1", "claim_id": "c1", "text": c1.text,
                "factual_verdict": "supported"},
               {"part_id": "c2", "claim_id": "c2", "text": c2.text,
                "factual_verdict": "insufficient_evidence",
                "status_detail": fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
                "gap_note": "источники не подтверждают этот пункт"}),
        uncertainty={"verified_blocks": [{
            "text": "Основной тезис подтверждён.", "claim_ids": ["c1", "c2"],
            "evidence_ids": [], "non_factual": False}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert "Основной тезис подтверждён." in out
    # Both claims are covered by the verified block, so no residual bullet.
    assert "Контекстная атрибуция." not in out

def test_unverified_media_caption_insufficient_keeps_missing_ocr_and_no_confirm():
    c1 = fsp.ClaimUnit(claim_id="c1",
                       text="В подписи указан курс для второй валюты.")
    cov = fsp.ClaimCoverage(
        claim=c1, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    note = ("На изображении мог быть текст, но распознавание ещё не готово "
            "— проверен только текст публикации.")
    part = {
        "part_id": "c1", "claim_id": "c1",
        "text": "В подписи указан курс для второй валюты.",
        "factual_verdict": "insufficient_evidence",
        "evidence_refs": [], "unverified_media": True,
        "media_note": note,
        "status_detail": fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        "gap_note": "источники не подтверждают этот пункт",
    }
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov,), parts=(part,), uncertainty={})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert out.count(note) == 1
    assert "— подтверждается" not in out
    assert "данных недостаточно" in out
def test_uncovered_substantive_part_is_still_disclosed_beside_verified_block():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Основной тезис.")
    c2 = fsp.ClaimUnit(claim_id="c2", text="Проверяемое числовое утверждение.")
    cov1 = fsp.ClaimCoverage(
        claim=c1, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED)
    cov2 = fsp.ClaimCoverage(
        claim=c2, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov1, cov2),
        parts=({"part_id": "c1", "claim_id": "c1", "text": c1.text,
                "factual_verdict": "supported"},
               {"part_id": "c2", "claim_id": "c2", "text": c2.text,
                "factual_verdict": "insufficient_evidence",
                "status_detail": fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
                "gap_note": "источники не подтверждают этот пункт"}),
        uncertainty={"verified_blocks": [{
            "text": "Основной тезис подтверждён.", "claim_ids": ["c1"],
            "evidence_ids": [], "non_factual": False}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert "Основной тезис подтверждён." in out
    assert "Проверяемое числовое утверждение." in out
    assert "источники не подтверждают этот пункт" in out


def test_opinion_and_forecast_parts_are_not_rendered_as_missing_fact_evidence():
    """A14 acceptance regression (general class): semantic opinion/forecast
    claims are not fact-checkable; their residual part rows must not claim
    «данных недостаточно / источники не подтверждают / проверяемой ссылки нет»,
    while an ordinary unconfirmed factual part keeps that honest disclosure."""
    opinion = fsp.ClaimUnit(
        claim_id="c1", text="По-моему, новый шрифт в меню отвратителен.",
        semantic_role="opinion")
    forecast = fsp.ClaimUnit(
        claim_id="c2", text="Через десять лет такие меню исчезнут.",
        semantic_role="forecast")
    fact = fsp.ClaimUnit(
        claim_id="c3", text="Новый шрифт выпущен в прошлом году.")
    def _missing(claim):
        return fsp.ClaimCoverage(
            claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
            status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
            outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
            gap_note="источники не подтверждают этот пункт")
    covs = (_missing(opinion), _missing(forecast), _missing(fact))
    env = _env(
        "По-моему, новый шрифт в меню отвратителен. Через десять лет такие "
        "меню исчезнут. Новый шрифт выпущен в прошлом году.")
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "parts": [
            {"part_id": "c1", "factual_verdict": "insufficient_evidence"},
            {"part_id": "c2", "factual_verdict": "insufficient_evidence"},
            {"part_id": "c3", "factual_verdict": "insufficient_evidence"},
        ],
    }, env)
    merged = fsvc.merge_claim_coverage(model, covs, ())
    by_id = {str(p.get("claim_id")): p for p in merged.parts}
    assert by_id["c1"]["semantic_role"] == "opinion"
    assert by_id["c2"]["semantic_role"] == "forecast"
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict=merged.factual_verdict,
        temporal_status=merged.temporal_status, evaluated_period={},
        evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=covs, parts=tuple(merged.parts),
        uncertainty={"verified_blocks": [{
            "text": "Это мнение и прогноз, а не фактические утверждения.",
            "claim_ids": [], "evidence_ids": [], "non_factual": True}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert "Это мнение и прогноз, а не фактические утверждения." in out
    lines = out.splitlines()
    opinion_line = next(x for x in lines if "отвратителен" in x)
    forecast_line = next(x for x in lines if "исчезнут" in x)
    fact_line = next(x for x in lines if "выпущен в прошлом году" in x)
    assert "мнение" in opinion_line.lower()
    assert "данных недостаточно" not in opinion_line
    assert "источники не подтверждают" not in opinion_line
    assert "проверяемой ссылки нет" not in opinion_line
    assert "прогноз" in forecast_line.lower()
    assert "данных недостаточно" not in forecast_line
    assert "источники не подтверждают" not in forecast_line
    assert "проверяемой ссылки нет" not in forecast_line
    assert "данных недостаточно" in fact_line
    assert "источники не подтверждают" in fact_line
