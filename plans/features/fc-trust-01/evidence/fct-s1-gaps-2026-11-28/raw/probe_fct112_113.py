# -*- coding: utf-8 -*-
"""FCT-112/FCT-113 probe: контракт части и ось типа утверждения.

Запуск из корня соответствующего checkout:
    python plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/raw/probe_fct112_113.py

Печатает наблюдаемые факты о ClaimUnit/плане/payload'е:
база 4cdd72e17 — полей нет, анкоры отдельным словарём, assertion_kind в
<claim_parts> отсутствует; кандидат — поля заполнены, анкоры = проекция
ClaimUnit, тип утверждения доходит до payload'а.
"""
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import factcheck_planner as fsp  # noqa: E402
from services import factcheck_service as fsvc  # noqa: E402
from services import temporal_factcheck as tf  # noqa: E402
from services.factcheck_suitability import (  # noqa: E402
    CHECKABLE_FACTUAL_CLAIM, DECISION_CHECKABLE, ClaimItem,
    SuitabilityDecision)

CLAIM = "Индекс S&P 500 упал на 2,1% 30 октября 2026 года."


def _decision(items):
    return SuitabilityDecision(
        decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
        claim_items=tuple(items), scope="web", reason_code=None,
        confidence=0.9, target_ref={"target_tg_message_id": 7712})


fields = {f.name for f in dataclasses.fields(fsp.ClaimUnit)}
print("ClaimUnit fields:", sorted(fields))
for name in ("subject", "predicate", "object", "negation", "author",
             "anchor_tg_message_id", "anchor_chat_id", "provenance",
             "assertion_kind"):
    print("  field %-20s -> %s" % (name, name in fields))

if "FACTCHECK_PIPELINE_V2_ENABLED" in {
        f.name for f in dataclasses.fields(type(__import__(
            "config.settings", fromlist=["settings"]).settings))}:
    pass
from config.settings import settings  # noqa: E402
old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
try:
    item = ClaimItem(text=CLAIM, claim_type=CHECKABLE_FACTUAL_CLAIM,
                     verifiable=True, source="reply_to", author="Аня",
                     anchor_tg_message_id=7712, anchor_chat_id=-100777)
    plan = fsp.build_retrieval_plan(_decision([item]), claim_text=CLAIM)
    unit = plan.claims[0]
    for name in ("subject", "predicate", "object", "negation", "author",
                 "anchor_tg_message_id", "anchor_chat_id", "provenance",
                 "assertion_kind"):
        print("  unit.%-20s = %r" % (name, getattr(unit, name, "<missing>")))
    print("anchor row:", dict(plan.claim_anchors[0]) if plan.claim_anchors
          else None)
    print("anchors == projection(units):",
          hasattr(fsp, "_anchor_rows_from_units")
          and plan.claim_anchors == fsp._anchor_rows_from_units(plan.claims))

    env = tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=-100777, target_tg_message_id=7712,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=7713, claim_text=CLAIM, claim_span=None,
        source_type="ocr", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="", analysis_as_of=0)
    parts = tf.decompose_claim(env)
    payload = fsvc.FactCheckService(aggregator=None, llm=None) \
        ._temporal_user_payload(env, parts, (), None)
    block = payload.split("<claim_parts>")[1].split("</claim_parts>")[0]
    print("claim_parts:", block)
    try:
        kinds = [p.get("assertion_kind") for p in json.loads(block)]
    except Exception:
        kinds = "<no assertion_kind>"
    print("part assertion kinds:", kinds)
finally:
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)
