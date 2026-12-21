"""P0 structured semantic contract for the former two-call factcheck tests.

The legacy active ``check_claim`` Analysts/Verbalizer two-call route was
replaced by the structured semantic contract (scope analysis -> semantic
retrieval/assessment -> temporal verdict/validator -> Writer verification).
Meaningful invariants (stage roles/isolation, honest failure, no raw draft,
plain table delivery, service-id removal) are asserted against that active
contract; only external boundaries (LLM JSON responses, search, fetch) are
controlled.
"""
from __future__ import annotations

import json
import re

import pytest

from config.settings import Settings
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services.factcheck_service import FactCheckService
from services.llm_client import LLMError

pytestmark = pytest.mark.system2


class _Limits:
    budgets_enabled = False
    budget_source = "test"
    budget_known = True


def _off_limits():
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="test", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)


class _Agg:
    def __init__(self, result="Заголовок\nСниппет хиты поиска\n"
                            "https://news.example/a"):
        self.result = result
        self.calls = []

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(str(query))
        trace = kw.get("trace")
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok", "latency_ms": 1}]
        return self.result


class _SemanticLLM:
    """Controlled external model boundary for the structured contract."""

    def __init__(self, *, writer_text="", invalid_scope=False,
                 verify_fn=None):
        self.writer_text = writer_text
        self.invalid_scope = invalid_scope
        self.verify_fn = verify_fn
        self.steps = []
        self.calls = []
        self.writer_inputs = []
        self.verify_inputs = []

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        self.calls.append({"step": step, "messages": messages, "msg": msg})
        if step == "semantic_scope_analyze":
            if self.invalid_scope:
                return "не json"
            block = re.search(r"<source_fragments>\n(.*?)\n</source_fragments>",
                              msg, re.S)
            frags = []
            if block:
                for m in re.finditer(
                        r"\[(src-\d+)\] \([^)]*\)\n(.*?)(?=\n\[src-\d+\]|\Z)",
                        block.group(1), re.S):
                    frags.append((m.group(1), m.group(2).strip()))
            fid, claim = (frags[0] if frags else ("src-1", "утверждение"))
            return json.dumps({
                "claims": [{"fragment_ids": [fid], "text": claim}],
                "exclusions": [],
                "queries": [{"text": f"проверка {claim}",
                             "purpose": "base", "public_safe": True}],
                "public_search_blocked": False,
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            cm = re.search(r"<claims>(.*?)</claims>", msg, re.S)
            dm = re.search(r"<documents>(.*?)</documents>", msg, re.S)
            claims = json.loads(cm.group(1)) if cm else []
            docs = json.loads(dm.group(1)) if dm else []
            out = []
            for cl in claims:
                for doc in docs:
                    parts = doc.get("parts") or [{"part_id": "part-1",
                                                   "text": doc.get("snippet", "")}]
                    part = parts[0]
                    out.append({
                        "claim_id": cl["claim_id"], "doc_id": doc["doc_id"],
                        "part_id": part["part_id"], "relation": "support",
                        "rationale": "смысл совпадает",
                        "quote": str(part.get("text") or "")[:200],
                    })
            return json.dumps({"assessments": out, "documents": []},
                              ensure_ascii=False)
        if step == "temporal_verdict":
            pm = re.search(r"<claim_parts>(.*?)</claim_parts>", msg, re.S)
            parts = []
            if pm:
                rows = json.loads(pm.group(1).replace("&quot;", '"')
                                  .replace("&lt;", "<").replace("&gt;", ">")
                                  .replace("&amp;", "&"))
                for row in rows:
                    parts.append({
                        "part_id": row.get("part_id"),
                        "factual_verdict": "supported",
                        "evidence_refs": ["ev-1"],
                        "evidence_quotes": {"ev-1": row.get("text", "")[:120]},
                    })
            return json.dumps({
                "factual_verdict": "supported", "temporal_status": "current",
                "evaluated_period": {"from": None, "to": None,
                                     "precision": "unknown"},
                "parts": parts, "uncertainty": {},
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            self.writer_inputs.append(msg)
            if callable(self.writer_text):
                return self.writer_text(len(self.writer_inputs))
            return self.writer_text
        if step == "semantic_verify_writer":
            self.verify_inputs.append(msg)
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            if self.verify_fn is not None:
                return json.dumps(self.verify_fn(txt, msg),
                                  ensure_ascii=False)
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": [],
                              "evidence_ids": [], "non_factual": True}],
            }, ensure_ascii=False)
        return "{}"


def _service(monkeypatch, *, target="земля плоская", writer_text="вердикт",
             llm=None, agg=None):
    async def _off_limits_async(chat_id=None):
        return _off_limits()

    monkeypatch.setattr(fsp, "resolve_factcheck_limits", _off_limits_async)
    monkeypatch.setattr(fsp, "resolve_factcheck_limits_sync",
                        lambda chat_id=None: _off_limits())
    async def _fake_fetch(self, url, **kw):
        return ("<html><body><p>" + str(target)
                + " — подтверждённый факт.</p></body></html>")
    monkeypatch.setattr("services.safe_fetch.SafeFetcher.fetch_text",
                        _fake_fetch)
    aggregator = agg if agg is not None else _Agg()
    model = llm if llm is not None else _SemanticLLM(writer_text=writer_text)
    return FactCheckService(aggregator, model), model, aggregator


class TestFactcheckTwoCall:
    @pytest.mark.asyncio
    async def test_valid_structured_semantic_pipeline(self, monkeypatch):
        service, llm, agg = _service(
            monkeypatch, target="земля плоская",
            writer_text="дерзкий вердикт")
        result = await service.check_claim("земля плоская")
        assert result == "дерзкий вердикт"
        assert llm.steps == [
            "semantic_scope_analyze", "semantic_assess_evidence",
            "temporal_verdict", "temporal_validator",
            "temporal_verbalize", "semantic_verify_writer"]
        assert agg.calls == ["проверка земля плоская"]
        # Writer получает проверенное содержание, а не старый payload
        # «АНАЛИЗ (JSON):» второго вызова.
        assert llm.writer_inputs and llm.writer_inputs[0].startswith(
            "ВЕРДИКТ (JSON):\n")
        payload = json.loads(llm.writer_inputs[0].split("\n", 1)[1])
        assert payload["claim"] == "земля плоская"
        assert payload["verdict"] == "утверждение подтверждается доступными данными"
        assert "{max_symbols}" not in llm.writer_inputs[0]
        assert not any("АНАЛИЗ (JSON):" in c["msg"] for c in llm.calls)

    @pytest.mark.asyncio
    async def test_writer_stage_isolated_from_chat_context_secret(
            self, monkeypatch):
        service, llm, _agg = _service(monkeypatch, target="тезис",
                                      writer_text="ответ")
        await service.check_claim(
            "тезис",
            chat_context="<chat_context>СЕКРЕТ</chat_context>")
        writer_call = next(
            c for c in llm.calls if c["step"] == "temporal_verbalize")
        assert "СЕКРЕТ" not in writer_call["msg"]
        assert "chat_context" not in writer_call["msg"]
        assert "хиты поиска" not in writer_call["msg"]
        verify_call = next(
            c for c in llm.calls if c["step"] == "semantic_verify_writer")
        assert "СЕКРЕТ" not in verify_call["msg"]

    @pytest.mark.asyncio
    async def test_invalid_scope_json_is_honest_error(self, monkeypatch):
        llm = _SemanticLLM(invalid_scope=True)
        service, _llm, agg = _service(monkeypatch, llm=llm)
        with pytest.raises(LLMError):
            await service.check_claim("тезис")
        assert agg.calls == []

    @pytest.mark.asyncio
    async def test_foreign_url_writer_answer_rejected(self, monkeypatch):
        service, llm, _agg = _service(
            monkeypatch, target="тезис",
            writer_text="Подробнее: https://fake.example/invented")
        result = await service.check_claim("тезис")
        assert "fake.example" not in result
        assert result

    @pytest.mark.asyncio
    async def test_plain_table_delivered_without_reroll(self, monkeypatch):
        table = "| a | b |\n|---|---|"
        service, llm, _agg = _service(
            monkeypatch, target="тест", writer_text=table)
        result = await service.check_claim("тест")
        assert result == table
        assert llm.steps.count("temporal_verbalize") == 1
        assert "temporal_verbalize_repair" not in llm.steps

    @pytest.mark.asyncio
    async def test_kill_switch_off_uses_same_semantic_route(
            self, monkeypatch):
        monkeypatch.setattr(Settings, "SYSTEM2_FACTCHECK_ENABLED", False)
        service, llm, _agg = _service(monkeypatch, writer_text="ответ")
        result = await service.check_claim("тест")
        assert result == "ответ"
        assert "semantic_scope_analyze" in llm.steps
        assert "temporal_verbalize" in llm.steps
        assert "semantic_verify_writer" in llm.steps
        assert not any("третейский судья" in c["msg"] for c in llm.calls)

    @pytest.mark.asyncio
    async def test_phantom_service_id_not_published(self, monkeypatch):
        service, _llm, _agg = _service(
            monkeypatch, target="тест",
            writer_text="вердикт fact:999 хвост")
        result = await service.check_claim("тест")
        assert "fact:999" not in result

    @pytest.mark.asyncio
    async def test_empty_writer_answer_falls_back_honestly(
            self, monkeypatch):
        service, _llm, _agg = _service(
            monkeypatch, target="тезис", writer_text="   ")
        result = await service.check_claim("тезис")
        assert result
        assert result.strip()
        assert "ВЕРДИКТ" not in result
