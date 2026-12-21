"""Repro for product defects discovered during B5 test-A migration.

Run from repo root: PYTHONPATH=. python plans/features/r05-fc-p0/evidence/tests-a/repro_product_defects.py
"""
import asyncio
import json
import re

from services import temporal_factcheck as tf
from services import factcheck_planner as fsp
from services import factcheck_service as fsvc
from services.factcheck_service import FactCheckService


class DB:
    async def get_smart_message_origin_block(self, c, t):
        return {"text": "A. B.", "caption": None, "origin_type": None,
                "origin_sent_at": None, "sent_at": 1,
                "current_revision": None, "content_hash": None,
                "origin_sender_user_id": None, "origin_chat_id": None,
                "origin_display_name": None, "author_name": None,
                "forward_source": None}


async def make_env():
    env, _ = await tf.build_envelope(
        DB(), tf.InputRef(kind="reply", chat_id=-1,
                          target_tg_message_id=1,
                          trigger_tg_message_id=2))
    return env


async def main():
    env = await make_env()
    # BUG 1: validator downgrade overridden by merge_claim_coverage.
    draft = tf.verdict_from_payload({
        "factual_verdict": "supported", "temporal_status": "current",
        "parts": [{"part_id": "p1", "factual_verdict": "supported"},
                  {"part_id": "p2", "factual_verdict": "supported"}]}, env)
    corrected, applied = tf.apply_validator(
        draft, {"agree": False,
                "corrected_factual_verdict": "insufficient_evidence",
                "note": "validator disagrees"}, env)
    print("BUG1 after apply_validator:", corrected.factual_verdict,
          [p.get("factual_verdict") for p in corrected.parts])
    unit = fsp.ClaimUnit(claim_id="c1", text="A",
                         claim_type=fsp.CLAIM_TYPE_FACT)
    item = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://e/a",
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="model:support",
        strength="direct", opened=True)
    cov = fsp.ClaimCoverage(
        claim=unit, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(item,),
        citation_ids=("ev-1",), queries_count=1, candidates=1, opened=1)
    merged = fsvc.merge_claim_coverage(
        corrected, (cov,),
        ({"evidence_id": "ev-1", "url": "https://e/a", "support": "A",
          "opened": True},))
    print("BUG1 after merge_claim_coverage:", merged.factual_verdict,
          [p.get("factual_verdict") for p in merged.parts])

    # BUG 2: model analytical basis parts replaced by empty-evidence coverage.
    env2 = await make_env()
    verdict = tf.verdict_from_payload({
        "factual_verdict": "mixed", "temporal_status": "current",
        "parts": [{"part_id": "p1", "claim_id": "p1", "text": "part1",
                   "factual_verdict": "refuted"}],
        "uncertainty": {"basis": "internal arithmetic"}}, env2)
    cov2 = fsp.ClaimCoverage(
        claim=unit, search_status=fsp.CLAIM_SEARCH_PROVIDER_FAILED,
        status_detail=fsp.CLAIM_STATUS_PROVIDER_ERROR,
        outcome=fsp.CLAIM_OUTCOME_TECHNICAL, evidence=(),
        citation_ids=(), queries_count=1, candidates=0, opened=0,
        gap_note="provider error")
    merged2 = fsvc.merge_claim_coverage(verdict, (cov2,), ())
    print("BUG2 model parts before:",
          [(p.get("part_id"), p.get("factual_verdict"))
           for p in verdict.parts], "factual", verdict.factual_verdict)
    print("BUG2 model parts after :",
          [(p.get("part_id"), p.get("factual_verdict"))
           for p in merged2.parts], "factual", merged2.factual_verdict)

    # BUG 3: direct check_claim_envelope without coverage rejects Writer.
    class LLM:
        async def generate(self, messages, **kw):
            step = kw.get("step")
            msg = str((messages or [{}])[-1].get("content") or "")
            if step == "semantic_scope_analyze":
                return json.dumps({
                    "claims": [{"fragment_ids": ["src-1"], "text": "A",
                                "role": "fact", "claim_type": "fact"}],
                    "exclusions": [],
                    "queries": [{"text": "A", "purpose": "base",
                                 "public_safe": True}],
                    "public_search_blocked": False})
            if step == "temporal_verdict":
                return json.dumps({
                    "factual_verdict": "insufficient_evidence",
                    "temporal_status": "unknown", "parts": []})
            if step == "semantic_verify_writer":
                am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
                txt = am.group(1) if am else ""
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": txt, "claim_ids": ["c1"],
                                  "evidence_ids": []}]})
            return "Живой вывод."

    env3 = await make_env()
    run = await FactCheckService(None, LLM()).check_claim_envelope(env3)
    print("BUG3 direct envelope verdict_text:", repr(run.verdict_text))


asyncio.run(main())
