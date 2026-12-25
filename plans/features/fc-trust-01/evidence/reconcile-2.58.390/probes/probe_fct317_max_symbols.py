"""FCT-317 deterministic wiring probe for product candidate b5d1dda52 / 2.58.390.

External boundaries controlled: LLM JSON/text responses, search result string,
SafeFetcher text. Product path is real: FactCheckService.check_claim ->
check_claim_envelope -> semantic scope/retrieval/assessment/verdict ->
_temporal_verbalize -> semantic writer verification.

Checks:
1. hot cache limits.factcheck_max_symbols=555 reaches the active factcheck
   Writer system prompt ({max_symbols} substituted, no placeholder left);
2. without cache, settings.FACTCHECK_MAX_SYMBOLS (4000) is used;
3. answer-length setting is separate from search-evidence budget keys and
   factcheck cooldown (existing suite covers single-flight/antispam).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys

sys.path.insert(0, os.getcwd())

from config.settings import APP_VERSION, settings
from services import factcheck_planner as fsp
from services import hot_config as hot
from services.factcheck_service import FactCheckService


class _FakeCache:
    def __init__(self, values=None):
        self._settings = dict(values or {})
        self.pg_available = False

    def get(self, key, default=None):
        return self._settings.get(key, default)

    async def set(self, key, value, category):
        self._settings[key] = value


class _Agg:
    def __init__(self, result="Заголовок\nСниппет хиты поиска\nhttps://news.example/a"):
        self.result = result
        self.calls = []
        self.max_args = []

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(str(query))
        self.max_args.append(max_symbols)
        trace = kw.get("trace")
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [
                {"provider": "fake", "outcome": "ok", "reason": "ok",
                 "latency_ms": 1}
            ]
        return self.result


class _SemanticLLM:
    """Controlled external model boundary for the structured contract."""

    def __init__(self, *, writer_text="дерзкий вердикт"):
        self.writer_text = writer_text
        self.steps = []
        self.calls = []
        self.writer_systems = []

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        self.calls.append({"step": step, "messages": messages, "msg": msg})
        if step == "semantic_scope_analyze":
            block = re.search(
                r"<source_fragments>\n(.*?)\n</source_fragments>", msg, re.S)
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
                    parts = doc.get("parts") or [
                        {"part_id": "part-1", "text": doc.get("snippet", "")}]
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
                        "evidence_quotes": {
                            "ev-1": row.get("text", "")[:120]},
                    })
            return json.dumps({
                "factual_verdict": "supported",
                "temporal_status": "current",
                "evaluated_period": {"from": None, "to": None,
                                     "precision": "unknown"},
                "parts": parts,
                "uncertainty": {},
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            sys_msg = ""
            for m in (messages or ()):
                if isinstance(m, dict) and m.get("role") == "system":
                    sys_msg = str(m.get("content") or "")
                    break
            self.writer_systems.append(sys_msg)
            return self.writer_text
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": [],
                              "evidence_ids": [], "non_factual": True}],
            }, ensure_ascii=False)
        return "{}"


def _off_limits():
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="test", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)


async def _fake_fetch(self, url, **kw):
    return "<html><body><p>подтверждённый факт.</p></body></html>"


def _check(cond, message):
    print(("PASS: " if cond else "FAIL: ") + message)
    if not cond:
        raise AssertionError(message)


async def _run_active(label):
    agg = _Agg()
    llm = _SemanticLLM()
    service = FactCheckService(agg, llm)
    result = await service.check_claim("земля плоская")
    systems = [s for s in llm.writer_systems if s]
    print(f"case={label} result={result!r} steps={llm.steps}")
    print(f"case={label} search_calls={agg.calls} max_args={agg.max_args}")
    _check(result == "дерзкий вердикт",
           f"{label}: active check_claim returned verified writer text")
    _check(bool(systems),
           f"{label}: temporal_verbalize system prompt captured")
    return systems[0]


async def main():
    print(f"APP_VERSION={APP_VERSION}")
    print(f"settings.FACTCHECK_MAX_SYMBOLS={settings.FACTCHECK_MAX_SYMBOLS}")
    from services.factcheck_prompts import FACTCHECK_VERBALIZER_SYSTEM_PROMPT
    _check("{max_symbols}" in FACTCHECK_VERBALIZER_SYSTEM_PROMPT,
           "active verbalizer prompt has runtime {max_symbols} placeholder")

    orig_sync = fsp.resolve_factcheck_limits_sync

    async def _limits_async(chat_id=None):
        return _off_limits()

    fsp.resolve_factcheck_limits = _limits_async
    fsp.resolve_factcheck_limits_sync = lambda chat_id=None: _off_limits()

    import services.safe_fetch as sf
    sf.SafeFetcher.fetch_text = _fake_fetch

    try:
        hot.set_config_cache(_FakeCache({"limits.factcheck_max_symbols": 555}))
        hot_system = await _run_active("hot_cache")
        _check("ОБЪЕМ: не более 555 символов" in hot_system,
               "hot cache 555 substituted into real Writer system prompt")
        _check("{max_symbols}" not in hot_system,
               "hot cache path leaves no {max_symbols} placeholder")
        _check("не более 4000 символов" not in hot_system,
               "hot cache path does not silently use settings default 4000")
        _check(hot.get("limits.factcheck_cooldown_seconds",
                       settings.FACTCHECK_COOLDOWN_SECONDS)
               == settings.FACTCHECK_COOLDOWN_SECONDS,
               "max_symbols-only hot cache leaves cooldown at settings default")

        hot.set_config_cache(None)
        fallback_system = await _run_active("settings_fallback")
        expected = f"ОБЪЕМ: не более {settings.FACTCHECK_MAX_SYMBOLS} символов"
        _check(expected in fallback_system,
               f"no-cache fallback substitutes settings {settings.FACTCHECK_MAX_SYMBOLS}")
        _check("{max_symbols}" not in fallback_system,
               "fallback path leaves no {max_symbols} placeholder")
        _check("не более 555 символов" not in fallback_system,
               "fallback path does not retain hot cache value")

        separation_cache = _FakeCache({
            "limits.factcheck_max_symbols": 555,
            "limits.factcheck_cooldown_seconds": 7.0,
        })
        hot.set_config_cache(separation_cache)
        limits = orig_sync(None)
        print("separation_limits=" + json.dumps(limits.as_meta(), sort_keys=True))
        _check(limits.search_text_chars == fsp.FACTCHECK_SEARCH_TEXT_CHARS,
               "search_text_chars evidence budget stays separate from max_symbols")
        _check(limits.base_seconds == fsp.FACTCHECK_BUDGET_SECONDS
               and limits.max_seconds == fsp.FACTCHECK_BUDGET_SECONDS_MAX,
               "retrieval time budgets stay separate from max_symbols")
        _check(limits.total_queries == fsp.FACTCHECK_QUERIES_TOTAL,
               "query-count budget stays separate from max_symbols")
        _check(hot.get("limits.factcheck_max_symbols",
                       settings.FACTCHECK_MAX_SYMBOLS) == 555,
               "hot max_symbols value is read independently")
        _check(hot.get("limits.factcheck_cooldown_seconds",
                       settings.FACTCHECK_COOLDOWN_SECONDS) == 7.0,
               "cooldown key is independently read from hot cache")
        _check(hot.get("limits.factcheck_cooldown_seconds",
                       settings.FACTCHECK_COOLDOWN_SECONDS)
               != settings.FACTCHECK_MAX_SYMBOLS,
               "cooldown value is not conflated with answer length")
        print("ALL CHECKS PASSED")
    finally:
        hot.set_config_cache(None)


if __name__ == "__main__":
    asyncio.run(main())
