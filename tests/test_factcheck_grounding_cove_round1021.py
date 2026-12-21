"""F2 (T-1954…T-1958, ADR-1021-2) — интеграция strict grounding + CoVe.

Покрытие:
  * фантомный тег из вердикта вырезается, реальный (из контекста) — остаётся;
  * CoVe-черновик `<reasoning>` срезается, вердикт после `</reasoning>` доходит;
  * пустые допустимые якоря — валидатор не падает и не «изобретает» теги;
  * grounding работает и на Full Tool Access-пути (регресс 10.20);
  * R17: в логах только counts.
"""
import json
import logging
import re
import types
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.factcheck_prompts import (
    FACTCHECK_SYSTEM_PROMPT,
    PREV_FACTCHECK_R1021_SYSTEM_PROMPT,
)
from services.factcheck_service import FactCheckService
from services.llm_client import LLMBadResponseError, LLMChatResult


class _SemanticLLM:
    """Controlled model boundary for the active structured semantic route."""

    def __init__(self, writer_text):
        self.writer_text = writer_text
        self.steps = []

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            block = re.search(
                r"<source_fragments>\n(.*?)\n</source_fragments>", msg, re.S)
            frags = []
            if block:
                for m in re.finditer(
                        r"\[(src-\d+)\] \([^)]*\)\n(.*?)"
                        r"(?=\n\[src-\d+\]|\Z)", block.group(1), re.S):
                    frags.append((m.group(1), m.group(2).strip()))
            claims = [{"fragment_ids": [fid], "text": text,
                       "role": "fact"} for fid, text in frags]
            return json.dumps({
                "claims": claims, "exclusions": [],
                "queries": [{"text": "проверка факта", "purpose": "base",
                             "public_safe": True}],
                "public_search_blocked": False}, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            return json.dumps({"assessments": [], "documents": []},
                              ensure_ascii=False)
        if step == "temporal_verdict":
            return json.dumps({
                "factual_verdict": "insufficient_evidence",
                "temporal_status": "unknown",
                "evaluated_period": {"from": None, "to": None},
                "parts": [], "uncertainty": {}}, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True}, ensure_ascii=False)
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            return self.writer_text
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": ["c1"],
                              "evidence_ids": []}]}, ensure_ascii=False)
        return "{}"


class _Agg:
    def __init__(self, search_results="хиты"):
        self.search_results = search_results
        self.calls = []

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(str(query))
        trace = kw.get("trace")
        if trace is not None:
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok", "latency_ms": 1}]
            trace["provider"] = "fake"
        return self.search_results


def _service(raw_answer, search_results="хиты"):
    aggregator = _Agg(search_results)
    llm = _SemanticLLM(raw_answer)
    return FactCheckService(aggregator, llm), llm


class TestGroundingIntegration:
    """Grounding enforcement at the active FactCheckService finalizer.

    The P0 structured-semantic check_claim entry no longer uses the legacy
    single/two-call grounding protocol; FactCheckService._finalize_text is
    still the active grounding boundary for the legacy single pipeline
    (kill-switch/rollback).  Tests keep the exact grounding invariants there.
    """

    def _finalize(self, answer, *, trusted=""):
        svc = FactCheckService(None, None)
        return svc._finalize_text(answer, False, "", "", trusted)

    def test_phantom_stripped_real_kept(self):
        context = "история: [04.2023 | Автор | fact:2574] всё"
        answer = "вердикт [04.2023 | fact:2574] и бред [01.2099 | fact:777]"
        result = self._finalize(answer, trusted=context)
        assert "[04.2023 | fact:2574]" in result
        assert "fact:777" not in result
        assert "01.2099" not in result

    def test_claim_anchor_is_untrusted_and_stripped(self):
        # S10.21-5: `<claim>` — НЕдоверенный источник. Тег, чей id/дата есть
        # только в тексте проверяемого сообщения, вырезается.
        claim = "тезис [05.2021 | Автор | fact:42]"
        assert "fact:42" in claim
        result = self._finalize("см. [05.2021 | fact:42]")
        assert "fact:42" not in result

    def test_trusted_search_anchor_kept(self):
        # S10.21-5: якорь из доверенной выдачи поиска — сохраняется.
        result = self._finalize(
            "см. [05.2021 | fact:42]",
            trusted="источник [05.2021 | Автор | fact:42]")
        assert "[05.2021 | fact:42]" in result

    def test_no_anchors_phantom_removed_without_crash(self):
        result = self._finalize("пустой контекст [04.2023 | fact:2574]")
        assert result.strip() == "пустой контекст"
        assert "fact:2574" not in result

    def test_date_only_tag_stripped_when_not_grounded(self):
        # S10.21-4: метка с датой без fact:ID режется, если даты нет в
        # контексте; голая дата вне метки не трогается.
        result = self._finalize("верно [04.2024 | Автор: X], это было 04.2024")
        assert "[04.2024 | Автор: X]" not in result
        assert "04.2024" in result

    def test_grounding_counts_logged_without_content(self, caplog):
        with caplog.at_level(logging.INFO, logger="services.factcheck_service"):
            self._finalize("вердикт [01.2099 | fact:777]")
        msgs = [r.message for r in caplog.records]
        assert any("stripped_phantom=1" in m for m in msgs)
        # R17: содержимое вердикта в лог не попадает
        assert not any("fact:777" in m for m in msgs)


class TestCoVeIntegration:
    @pytest.mark.asyncio
    async def test_reasoning_block_sliced_verdict_after(self):
        answer = (
            "<reasoning>\nнайдено: факт A\nсверка: совпало\nнет: ничего\n"
            "</reasoning>\nэто вердикт по существу"
        )
        svc, _ = _service(answer)
        result = await svc.check_claim("текст")
        assert result.strip() == "это вердикт по существу"
        assert "<reasoning>" not in result and "</reasoning>" not in result

    @pytest.mark.asyncio
    async def test_reasoning_only_answer_is_empty(self):
        svc, llm = _service("<reasoning>только черновик</reasoning>")
        result = await svc.check_claim("текст")
        # Reasoning draft is never published; the structured route returns
        # an honest verified/limit response instead of the draft.
        assert "только черновик" not in result
        assert "<reasoning>" not in result
        assert llm.steps.count("temporal_verbalize") == 1
        assert result.strip()

    def test_cove_instruction_in_prompt_by_default(self):
        assert "<reasoning>" in FACTCHECK_SYSTEM_PROMPT
        assert "</reasoning>" in FACTCHECK_SYSTEM_PROMPT
        assert "ПОСЛЕ </reasoning>" in FACTCHECK_SYSTEM_PROMPT
        assert "недопустимы" in FACTCHECK_SYSTEM_PROMPT

    def test_prev_r1021_has_no_cove(self):
        assert "<reasoning>" not in PREV_FACTCHECK_R1021_SYSTEM_PROMPT


class _FakeLLM:
    def __init__(self, results):
        self._results = list(results)
        self.calls = []

    async def generate_chat(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        return self._results.pop(0)

    async def generate(self, messages, **kwargs):  # pragma: no cover
        return "plain"


class _FakeRouter:
    async def dispatch(self, name, arguments, ctx):
        return "ok"


class TestGroundingOnToolAccessPath:
    def test_tool_loop_verdict_grounded(self):
        # Tool-context anchors remain trusted at the active service finalizer
        # (same grounding boundary); phantom anchors still removed and CoVe
        # reasoning block sliced.
        class _Raw:
            def __init__(self):
                self.tool_context = "[04.2023 | Автор | fact:2574]"

            def __str__(self):
                return ("<reasoning>черновик</reasoning>итог "
                        "[04.2023 | fact:2574] и фантом [09.2099 | fact:3]")

        svc = FactCheckService(None, None)
        result = svc._finalize(_Raw(), True, "", "")
        from services.reply_postprocess import strip_reasoning_tags
        result = strip_reasoning_tags(result).strip()
        assert result == "итог [04.2023 | fact:2574] и фантом"
        assert "fact:3" not in result
