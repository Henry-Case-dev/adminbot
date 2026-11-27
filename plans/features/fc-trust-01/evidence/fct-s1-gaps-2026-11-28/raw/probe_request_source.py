# -*- coding: utf-8 -*-
"""RV-S1-01 probe: `source` request-origin анкора (base vs candidate).

Запуск из корня соответствующего checkout:
    python plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/raw/probe_request_source.py

Печатает строку claim_anchors для части, пришедшей из сообщения ЗАПРОСА.
База 4cdd72e17 и исправленный кандидат: source="user_request".
Кандидат до фикса (56e3d1240): source="" при origin="user_request".
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import settings  # noqa: E402
from services import factcheck_planner as fsp  # noqa: E402
from services.factcheck_suitability import (  # noqa: E402
    CHECKABLE_FACTUAL_CLAIM, DECISION_CHECKABLE, SuitabilityDecision)

CLAIM = "Правда ли, что тариф вырос?"
decision = SuitabilityDecision(
    decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
    claim_items=(), scope="web", reason_code=None, confidence=0.9,
    target_ref={"target_tg_message_id": 7712})

old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
try:
    kwargs = dict(
        subject_origin="request", subject_request_text=CLAIM,
        subject_anchor_tg_message_id=55, subject_author="Аня")
    try:
        plan = fsp.build_retrieval_plan(
            decision, claim_text=CLAIM, subject_anchor_chat_id=-100777,
            **kwargs)
    except TypeError:          # база: аддитивного kwargs ещё нет
        plan = fsp.build_retrieval_plan(decision, claim_text=CLAIM, **kwargs)
    print("plan:", plan is not None)
    row = dict(plan.claim_anchors[0])
    print("anchor row:", sorted(row.items()))
    print("source:", repr(row.get("source")), "| origin:",
          repr(row.get("origin")))
    unit = plan.claims[0]
    prov = {k: v for k, v in (getattr(unit, "provenance", ()) or ())}
    print("unit provenance:", sorted(prov.items()))
finally:
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)
