"""Tests for services/factcheck_service.py (T-252-B, Section 42.6/42.10).

build_user_content: XML-структура, is_forward/forward_source, user_hint
опционален, escape_xml_text. check_claim: пайплайн aggregator→LLM→cleanup,
подстановка {max_symbols}, проброс ошибок.
"""
from tests.support.verifier_fixtures import attach_test_quotes as _attach_test_quotes
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.settings import settings
from services.factcheck_service import FactCheckService
from services.llm_client import LLMBadResponseError, LLMError
from services.search_aggregator import AllSearchEnginesFailedException



class TestBuildUserContent:
    def test_claim_without_attributes(self):
        content = FactCheckService.build_user_content(
            "Земля плоская", None, None, "хиты поиска"
        )
        assert content.startswith("<claim>Земля плоская</claim>")
        assert "<user_hint>" not in content
        assert "<search_results>хиты поиска</search_results>" in content

    def test_forward_source_adds_is_forward(self):
        content = FactCheckService.build_user_content(
            "текст", None, "Канал X @chx", "хиты"
        )
        assert '<claim is_forward="true" forward_source="Канал X @chx">текст</claim>' in content

    def test_user_hint_optional_and_included_when_given(self):
        without = FactCheckService.build_user_content("т", None, None, "х")
        assert "<user_hint>" not in without
        with_hint = FactCheckService.build_user_content("т", "про дату", None, "х")
        assert "<user_hint>про дату</user_hint>" in with_hint

    def test_xml_escape_applied_to_claim_and_results(self):
        content = FactCheckService.build_user_content(
            "<a> & </a>", None, None, "<b> & </b>"
        )
        assert "<claim>&lt;a&gt; &amp; &lt;/a&gt;</claim>" in content
        assert "<search_results>&lt;b&gt; &amp; &lt;/b&gt;</search_results>" in content

    def test_quote_escaped_in_forward_source(self):
        content = FactCheckService.build_user_content(
            "т", None, 'канал "во благо"', "х"
        )
        assert 'forward_source="канал &quot;во благо&quot;"' in content

    def test_user_hint_escaped(self):
        content = FactCheckService.build_user_content("т", "<x> & y", None, "х")
        assert "<user_hint>&lt;x&gt; &amp; y</user_hint>" in content


@pytest.fixture(autouse=True)
def _fake_safe_fetch(monkeypatch):
    from services import safe_fetch

    async def fetch(self, url, **kw):
        return ("<html><body><article><p>Текст источника для проверки "
                "утверждения.</p></article></body></html>")

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fetch)


class _SemanticLLM:
    """Controlled LLM boundary for the structured factcheck contract."""
    def __init__(self, *, claim="текст", writer="вердикт", fail_step=None):
        self.claim = claim
        self.writer = writer
        self.fail_step = fail_step
        self.calls = []
        self.messages = []

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        self.calls.append(step)
        self.messages.append(str((messages or [{}])[-1].get("content") or ""))
        if self.fail_step == step:
            raise LLMError("llm сдох")
        import json, re
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            return json.dumps({
                "claims": [{"fragment_ids": ["src-1"], "text": self.claim,
                            "role": "fact", "claim_type": "fact",
                            "negation": None, "modality": "fact"}],
                "exclusions": [],
                "queries": [{"text": "семантический запрос",
                             "purpose": "base", "public_safe": True}]})
        if step == "semantic_assess_evidence":
            dm = re.search(r"<documents>(.*?)</documents>", msg, re.S)
            docs = json.loads(dm.group(1)) if dm else []
            cm = re.search(r"<claims>(.*?)</claims>", msg, re.S)
            claims = json.loads(cm.group(1)) if cm else []
            out = []
            for cl in claims:
                for doc in docs:
                    part = doc["parts"][0] if doc.get("parts") else {"part_id": "part-1", "text": doc.get("snippet", "")}
                    out.append({
                        "claim_id": cl["claim_id"], "doc_id": doc["doc_id"],
                        "part_id": part["part_id"], "relation": "support",
                        "rationale": "совпадает", "quote": part["text"][:120],
                    })
            return json.dumps({"assessments": out, "documents": []})
        if step == "temporal_verdict":
            return json.dumps({
                "factual_verdict": "supported", "temporal_status": "current",
                "evaluated_period": {}, "uncertainty": {},
                "parts": [{"part_id": "c1", "factual_verdict": "supported",
                           "evidence_refs": ["ev-1"]}]})
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            return self.writer
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            return json.dumps(_attach_test_quotes({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": ["c1"],
                              "evidence_ids": ["ev-1"]}]}, msg))
        return "{}"


class _Search:
    def __init__(self, result="Title\nSnippet\nhttps://news.example/a",
                 error=None):
        self.calls = []
        self.result = result
        self.error = error

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(query)
        if self.error is not None:
            raise self.error
        return self.result


class TestCheckClaim:
    @pytest.mark.asyncio
    async def test_structured_pipeline_uses_semantic_scope_search_and_verify(self):
        agg = _Search()
        llm = _SemanticLLM(claim="Земля круглая", writer="Земля круглая — так и есть.")
        service = FactCheckService(agg, llm)
        result = await service.check_claim("Земля круглая")
        assert result.strip()
        assert agg.calls == ["семантический запрос"]
        assert "semantic_scope_analyze" in llm.calls
        assert "semantic_assess_evidence" in llm.calls
        assert "semantic_verify_writer" in llm.calls

    @pytest.mark.asyncio
    async def test_cleanup_applied_to_llm_output(self):
        agg = _Search()
        llm = _SemanticLLM(claim="текст", writer="«ёлочки» — тире")
        service = FactCheckService(agg, llm)
        result = await service.check_claim("текст")
        assert '"ёлочки" - тире' in result

    @pytest.mark.asyncio
    async def test_search_failure_is_honest_technical_result_not_fake_success(self):
        agg = _Search(error=AllSearchEnginesFailedException("все упали",
                                                            reason="provider_error"))
        llm = _SemanticLLM(claim="текст", writer="текст подтверждён")
        service = FactCheckService(agg, llm)
        result = await service.check_claim("текст")
        assert "текст подтверждён" not in result

    @pytest.mark.asyncio
    async def test_llm_failure_propagates(self):
        agg = _Search()
        llm = _SemanticLLM(claim="текст", fail_step="semantic_scope_analyze")
        service = FactCheckService(agg, llm)
        with pytest.raises(LLMError):
            await service.check_claim("текст")

    @pytest.mark.asyncio
    async def test_empty_answer_is_not_raw_draft(self):
        agg = _Search()
        llm = _SemanticLLM(claim="текст", writer="   ")
        service = FactCheckService(agg, llm)
        result = await service.check_claim("текст")
        assert result.strip()
        assert "temporal_verbalize" in llm.calls

    @pytest.mark.asyncio
    async def test_forward_source_is_passed_to_semantic_scope(self):
        agg = _Search()
        llm = _SemanticLLM(claim="текст", writer="вывод")
        service = FactCheckService(agg, llm)
        await service.check_claim("текст", None, "Канал")
        scope_msgs = [m for step, m in zip(llm.calls, llm.messages)
                      if step == "semantic_scope_analyze"]
        assert scope_msgs and "<attribution>Канал</attribution>" in scope_msgs[0]
