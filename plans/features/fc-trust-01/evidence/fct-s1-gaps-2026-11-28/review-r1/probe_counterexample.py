import json
from services import factcheck_planner as fsp
from services import factcheck_service as fsvc
from services import temporal_factcheck as tf
from services.factcheck_suitability import ClaimItem, SuitabilityDecision, CHECKABLE_FACTUAL_CLAIM, DECISION_CHECKABLE
from config.settings import settings
object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)

def item(text, source="literal", author=None, anchor=None, chat=None):
    return ClaimItem(text=text, claim_type=CHECKABLE_FACTUAL_CLAIM, verifiable=True,
                     source=source, author=author, anchor_tg_message_id=anchor, anchor_chat_id=chat)

def decision(items):
    return SuitabilityDecision(decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
        claim_items=tuple(items), scope="web", reason_code=None, confidence=0.9,
        target_ref={"target_tg_message_id": 1}, temporal_hint=False)

def coverage(claim):
    ev = fsp.ClaimEvidence(claim_id=claim.claim_id, evidence_id="ev1", url="https://e.org/a",
        role="supports", strength="direct", opened=True, basis=("entity",), snippet_only=False,
        independence_group="", independent=True, published_at_source="page", date_status="known")
    return fsp.ClaimCoverage(claim=claim, search_status="source_read", status_detail="verified",
        outcome="supported", reason_code="supported", gap_note="", evidence=(ev,), citation_ids=("ev1",))

def verdict(text, factual="supported"):
    return tf.TemporalVerdict(factual_verdict=factual, temporal_status="current", evaluated_period={},
        assessment_mode="data_only", as_of=0, parts=({"part_id":"c1","text":text,"factual_verdict":"supported","evidence_refs":["ev1"]},))

def merge(plan, label):
    claim = plan.claims[0]
    v = fsvc.merge_claim_coverage(verdict(claim.text), (coverage(claim),), ())
    print(label, "| kind=", claim.assertion_kind, "| signal=", claim.provenance_dict().get("assertion_signal"),
          "| verdict=", v.factual_verdict, "| warn=", "assertion_kind_unknown" in (v.uncertainty or {}))

plain = "Выручка компании выросла на 12% в 2025 году."
p1 = fsp.build_retrieval_plan(decision([item(plain)]), claim_text=plain)
merge(p1, "A plain/literal")

quote = "Министр заявил, что тарифы не вырастут."
p2 = fsp.build_retrieval_plan(decision([item(quote, source="quote")]), claim_text=quote)
merge(p2, "B quote/no-attribution")

p3 = fsp.build_retrieval_plan(decision([item(quote, source="quote")]), claim_text=quote, attribution_detected=True)
merge(p3, "C quote/attribution-tool")

img = "Расписание на завтра: 09:00."
p4 = fsp.build_retrieval_plan(decision([item(img)]), claim_text=img, claim_source_type="ocr")
merge(p4, "D ocr image")

# mixed request: glued question + material, source_type=caption
mixed = "Правда ли это? Цены выросли на 5% в мае."
p5 = fsp.build_retrieval_plan(decision([item("Цены выросли на 5% в мае.", author="Иван", anchor=9, chat=-100)]),
                              claim_text=mixed, subject_origin="mixed", subject_request_text="Правда ли это?",
                              subject_material_text="Цены выросли на 5% в мае.", claim_source_type="caption")
print("E mixed unit kinds:", [(u.claim_id, u.text[:28], u.assertion_kind) for u in p5.claims])

# anchors: projection, no text leakage
rows = p5.claim_anchors
print("F anchors==projection:", rows == fsp._anchor_rows_from_units(p5.claims),
      "| keys:", sorted(rows[0]) if rows else None,
      "| text leaked:", any(isinstance(v, str) and len(v) > 40 for r in rows for v in r.values()))

# old as_dict keys retained
d = fsp.ClaimUnit(claim_id="c1", text="x").as_dict()
print("G as_dict old keys ok:", all(k in d for k in ("claim_id","text","source_link","entities","metrics","units","timeframe","timezone","claim_type","foreign_terms","event_at","from_glued_request")))

# no lexicon: decision/normative never auto-assigned on indicative wording
for t in ("Правительство приняло решение запретить вывоз.", "Закон действовал на 1 мая 2025 года."):
    u = fsp.build_claim_units([item(t)], t)[0]
    print("H no-lexicon:", t[:30], "->", u.assertion_kind)
