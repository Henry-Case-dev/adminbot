"""Round 4 mechanical P0 verification probes (read-only product calls)."""
import asyncio
import json
import re

from services import chat_statistics as cs
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import search_aggregator as sa
from services import temporal_factcheck as tf

CHAT = -100777
ASSERTION = {"object": "Компания", "metric": "выбросы", "value": 10,
             "unit": "%", "sign": "+", "period": "2024", "base": "2023"}


def mentions(text):
    return [(f"nm-{i}", m)
            for i, m in enumerate(sem.numeric_mentions(text), 1)]


def builder_for(answer, mode):
    out = []
    for mid, m in mentions(answer):
        if m["value"] == "10":
            row = {"mention_id": mid, "kind": "assertion", "claim_id": "c1",
                   "assertion_id": "c1:a0",
                   **{k: ASSERTION[k] for k in (
                       "object", "metric", "value", "unit", "sign",
                       "period", "base")}}
            if mode == "wrong_currency":
                row["unit"] = "usd"
            elif mode == "wrong_object":
                row["object"] = "Завод"
            elif mode == "wrong_metric":
                row["metric"] = "доходы"
            elif mode == "wrong_sign":
                row["sign"] = "-"
            out.append(row)
        elif m["value"] == "2024":
            out.append({"mention_id": mid, "kind": "period", "claim_id": "c1",
                        "value": 2024, "unit": "year"})
        elif m["value"] == "2030":
            out.append({"mention_id": mid, "kind": "period", "claim_id": "c1",
                        "value": 2030, "unit": "year"})
        elif m["value"] == "1000":
            out.append({"mention_id": mid, "kind": "source_number",
                        "claim_id": "c1", "object": "автомобили",
                        "metric": "количество", "value": 1000, "unit": ""})
    return out


class LLM:
    def __init__(self, writer, mode="ok"):
        self.writer = writer
        self.mode = mode
        self.calls = []

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        msg = str((messages or [{}])[-1].get("content") or "")
        self.calls.append((step, msg))
        if step == "temporal_verbalize":
            return self.writer
        if step == "temporal_verbalize_repair":
            return ""
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            answer = am.group(1) if am else ""
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": answer, "claim_ids": ["c1"],
                              "evidence_ids": ["ev-1"]}],
                "numeric_bindings": builder_for(answer, self.mode),
            }, ensure_ascii=False)
        return "{}"


def active(writer, claim_text, mode="ok"):
    env = tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=claim_text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)
    verdict = tf.TemporalVerdict(
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, assessment_mode="contextual", as_of=1,
        evidence_refs=("ev-1",), uncertainty={},
        parts=({"part_id": "c1", "claim_id": "c1", "text": claim_text,
                "factual_verdict": "supported",
                "evidence_refs": ["ev-1"]},))
    claim = sem.SemanticClaim(
        "c1", claim_text,
        numeric_assertions=({**ASSERTION, "valid": True, "problems": []},))
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://e/a",
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="ok", strength="direct",
        opened=True)
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(ev,),
        citation_ids=("ev-1",))
    row = {"evidence_id": "ev-1", "url": "https://e/a",
           "support": "Компания снизила выбросы на 10% в 2024 году.",
           "opened": True}
    llm = LLM(writer, mode)
    svc = fsvc.FactCheckService(None, llm)
    vout = {}
    text = asyncio.run(svc._temporal_verbalize(
        env, verdict, False, "cid", coverage=(cov,), evidence=(row,),
        verification_out=vout, semantic_assessments=(),
        verification_evidence=(row,)))
    return text, [s for s, _ in llm.calls], bool(vout.get("rejected"))


print("== active positive ==")
for label, claim_text, writer in [
    ("simple", "Компания снизила выбросы на 10%.",
     "Компания снизила выбросы на 10%."),
    ("own_period", "Компания снизила выбросы на 10% в 2024 году.",
     "В 2024 году компания снизила выбросы на 10%."),
    ("count_1000",
     "Компания снизила выбросы на 10%, выпустив 1000 автомобилей.",
     "Компания снизила выбросы на 10%, выпустив 1000 автомобилей."),
    ("translation", "Компания снизила выбросы на 10%.",
     "The company cut emissions by 10%."),
    ("paraphrase", "Компания снизила выбросы на 10%.",
     "Предприятие сократило выбросы на 10%."),
]:
    text, steps, rejected = active(writer, claim_text)
    print(label, "steps=", steps, "text=", repr(text), "rejected=", rejected)

print("== active negative ==")
for label, writer, mode in [
    ("wrong_currency", "Компания снизила выбросы на 10 долларов.",
     "wrong_currency"),
    ("wrong_object", "Завод снизил выбросы на 10%.", "wrong_object"),
    ("wrong_metric", "Компания увеличила доходы на 10%.", "wrong_metric"),
    ("wrong_sign", "Компания увеличила выбросы на 10%.", "wrong_sign"),
    ("wrong_period_year", "В 2030 году компания снизила выбросы на 10%.",
     "ok"),
]:
    text, steps, rejected = active(writer, "Компания снизила выбросы на 10%.",
                                   mode)
    print(label, "steps=", steps, "text=", repr(text), "rejected=",
          rejected)

print("== measurement formal unit check ==")
metric = cs.MetricResult(
    metric_id="cs:deadbeef1234", status=cs.STATUS_OK, value=42,
    unit="messages", query_spec_hash="h", human_label="сообщений: 42",
    scope={"chat_id": CHAT}, coverage=cs.COVERAGE_KNOWN_COMPLETE,
    time_bounds={}, data_as_of=1760900000, watermark={})
mb = fsvc.build_numeric_contract(metric_results=(metric,))
for text in ("42 сообщения", "43 сообщения", "42 доллара",
             "42 километра", "42% акций"):
    print(repr(text), "->", fsvc.unvalidated_numbers(text, mb))

print("== B2 full evidence verifier payload ==")

class Cap(LLM):
    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        if step == "semantic_verify_writer":
            msg = str((messages or [{}])[-1].get("content") or "")
            self.captured = msg
        return await super().generate(messages, **kw)


async def b2():
    claim = sem.SemanticClaim("c1", "A")
    env = tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text="A", claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)
    verdict = tf.TemporalVerdict(
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, assessment_mode="contextual", as_of=1,
        evidence_refs=("ev-1", "ev-2"),
        uncertainty={"search_boundary": "CAVEAT_BOUNDARY"},
        parts=({"part_id": "c1", "claim_id": "c1", "text": "A",
                "factual_verdict": "supported",
                "evidence_refs": ["ev-1"]},))
    ev1 = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://e/a",
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="ok", strength="direct",
        opened=True)
    ev2 = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-2", url="https://e/b",
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="ok", strength="direct",
        opened=True)
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(ev1, ev2),
        citation_ids=("ev-1", "ev-2"))
    row1 = {"evidence_id": "ev-1", "url": "https://e/a",
            "support": "x" * 500 + " TAIL_ONE", "opened": True}
    row2 = {"evidence_id": "ev-2", "url": "https://e/b",
            "support": "SECOND_SUPPORT_TAIL", "opened": True}
    delivery = fsvc._pack_evidence((row1, row2), budget_chars=400)
    llm = Cap("Ответ.")
    svc = fsvc.FactCheckService(None, llm)
    out = await svc._temporal_verbalize(
        env, verdict, False, "cid", coverage=(cov,),
        evidence=delivery.rows, search_boundary="BOUNDARY",
        semantic_assessments=(), verification_evidence=tuple(delivery.all_rows))
    msg = getattr(llm, "captured", "")
    print("delivered_rows=", len(delivery.rows), "all_rows=",
          len(delivery.all_rows), "text=", repr(out),
          "TAIL_ONE=", "TAIL_ONE" in msg,
          "SECOND_SUPPORT_TAIL=", "SECOND_SUPPORT_TAIL" in msg,
          "caveats=", "CAVEAT_BOUNDARY" in msg and "BOUNDARY" in msg)
    ev_rows = json.loads(re.search(r"<evidence>(.*?)</evidence>", msg,
                                   re.S).group(1))
    print("verify_evidence_ids=", [r["evidence_id"] for r in ev_rows])

asyncio.run(b2())

print("== search budget trace separate from attempts ==")

class FakeAgg(sa.SearchAggregator):
    def __init__(self):
        self._tavily_api_key = "k"
        self._exa_api_key = "k"
        self._tavily_timeout = 1
        self._exa_timeout = 1
        self._ddg_timeout = 1
        self._max_results = 5
        self._client = None
        self.calls = []

    async def _search_tavily(self, query, timeout_budget=None):
        self.calls.append("tavily")
        return "x"


trace = {}
agg = FakeAgg()
try:
    asyncio.run(agg.search("q", timeout_budget=0.1, trace=trace))
except Exception as exc:
    print("attempts=", trace.get("attempts"), "budget_skips=",
          trace.get("budget_skips"), "calls=", agg.calls,
          "reason=", getattr(exc, "reason", None))

print("== dead legacy regex helpers removed ==")
for name in ("_NUMERIC_PHRASE_RE", "_CAPITALIZED_RE", "_ABBR_RE",
             "_QUOTED_RE", "_NEGATION_TOKEN_RE", "_VERB_LIKE_RE",
             "_SIGNATURE_DASH_RE", "_SIGNATURE_ASK_RE", "_PROMO_RE",
             "_LATIN_TOKEN_RE", "_LEGAL_RE", "_STATISTIC_RE",
             "_CAUSAL_TEXT_RE", "_OPINION_RE"):
    print(name, hasattr(fsp, name))
