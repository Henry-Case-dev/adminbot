import json
from services import factcheck_planner as fsp
from services.factcheck_suitability import ClaimItem, SuitabilityDecision, CHECKABLE_FACTUAL_CLAIM, DECISION_CHECKABLE
from config.settings import settings
object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)

def it(t, source="literal", author=None, anchor=None, chat=None):
    return ClaimItem(text=t, claim_type=CHECKABLE_FACTUAL_CLAIM, verifiable=True,
                     source=source, author=author, anchor_tg_message_id=anchor, anchor_chat_id=chat)

def dec(items):
    return SuitabilityDecision(decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
        claim_items=tuple(items), scope="web", reason_code=None, confidence=0.9,
        target_ref={"target_tg_message_id": 100}, temporal_hint=False)

S = {}
S["simple"] = dict(decision=dec([it("Цена выросла на 5% в мае.")]), claim_text="Цена выросла на 5% в мае.")
S["two_items"] = dict(decision=dec([it("Количество выросло.", author="Аня", anchor=10, chat=-1),
                                    it("Прибыль снизилась в 2024 году.", author="Боб", anchor=11, chat=-2)]),
                      claim_text="Количество выросло. Прибыль снизилась в 2024 году.")
S["request"] = dict(decision=dec([]), claim_text="Правда ли, что тариф вырос?",
                    subject_origin="request", subject_request_text="Правда ли, что тариф вырос?",
                    subject_anchor_tg_message_id=55, subject_author="Аня")
S["mixed"] = dict(decision=dec([it("Тариф вырос на 7%.", author="Боб", anchor=66, chat=-9)]),
                  claim_text="Правда ли это? Тариф вырос на 7%.", subject_origin="mixed",
                  subject_request_text="Правда ли это?", subject_material_text="Тариф вырос на 7%.")
S["material_anchor"] = dict(decision=dec([it("Тариф вырос на 7%.")]), claim_text="Абзац материала. Тариф вырос на 7%.",
                            subject_origin="material", subject_anchor_tg_message_id=77, subject_material_text="Абзац материала. Тариф вырос на 7%.")
S["quote"] = dict(decision=dec([it("Глава сказал, что налог снизят.", source="quote", author="Боб", anchor=88, chat=-9)]),
                  claim_text="Глава сказал, что налог снизят.")
S["empty"] = dict(decision=dec([]), claim_text="Одиночный тезис без частей.")
S["numbers"] = dict(decision=dec([it("Выручка составила 2,1 млрд рублей за 2025 год.")]),
                    claim_text="Выручка составила 2,1 млрд рублей за 2025 год.")

out = {}
for name, kw in S.items():
    plan = fsp.build_retrieval_plan(**kw)
    if plan is None:
        out[name] = None
        continue
    out[name] = {
        "queries": [(q.text, q.intent, getattr(q, "claim_id", None)) for q in plan.queries],
        "claims": [(u.claim_id, u.text, list(u.entities), list(u.metrics), u.timeframe, u.claim_type) for u in plan.claims],
        "anchors": [dict(r) for r in plan.claim_anchors],
    }
print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=1))
