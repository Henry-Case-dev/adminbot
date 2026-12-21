"""P0-R05-FC round 4: structured semantic numeric attestation contract.

Independent checks for the active Writer temporal path and the server-side
numeric integrity validator.  The model is the semantic boundary (correspondence
/ translation / paraphrase / object / metric / unit association); code checks
structured value/unit/sign/period/base/operands/operation and current-run IDs
without lexical token/stem matching.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest

from services import chat_statistics as cs
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import temporal_factcheck as tf

CHAT = -100777

ASSERTION_10 = {
    "object": "Компания", "metric": "выбросы", "value": 10,
    "unit": "%", "sign": "+", "period": "2024", "base": "2023",
}
ASSERTION_KM = {
    "object": "Трасса", "metric": "длина", "value": 1,
    "unit": "км", "sign": "+", "period": "2024", "base": "проект",
}


def _claim(text="Компания снизила выбросы на 10%.", *, assertion=None,
           claim_id="c1"):
    assertions = ()
    if assertion is not None:
        assertions = ({**assertion, "valid": True, "problems": []},)
    return sem.SemanticClaim(claim_id, text, numeric_assertions=assertions)


def _mention_ids(final_text):
    return [(f"nm-{i}", m)
            for i, m in enumerate(sem.numeric_mentions(final_text), 1)]


def _bindings_for(final_text, builder):
    out = []
    for mid, mention in _mention_ids(final_text):
        row = builder(mid, mention)
        if row is not None:
            out.append(row)
    return out


def _assertion_binding(mid, *, assertion=ASSERTION_10, **overrides):
    row = {
        "mention_id": mid, "kind": "assertion",
        "claim_id": "c1", "assertion_id": "c1:a0",
        **{k: assertion[k] for k in
           ("object", "metric", "value", "unit", "sign", "period", "base")},
    }
    row.update(overrides)
    return row


def _quotes_for_prompt(msg, evidence_ids=("ev-1",)):
    """Exact support substrings for controlled verifier fixtures."""
    try:
        m = re.search(r"<evidence>(.*?)</evidence>", str(msg or ""), re.S)
        rows = json.loads(m.group(1)) if m else []
        support = {str(r.get("evidence_id")): str(r.get("support") or "")
                   for r in rows if isinstance(r, dict)}
        out = []
        for eid in evidence_ids:
            text = support.get(str(eid), "").strip()
            if text:
                out.append({"evidence_id": str(eid), "quote": text[:300]})
        return out
    except Exception:
        return []


class _ActiveLLM:
    """Controlled model boundary for active temporal verbalize path."""
    def __init__(self, writer_text, binding_builder, *, repair_text=None,
                 reject_after_repair=False):
        self.writer_text = writer_text
        self.binding_builder = binding_builder
        self.repair_text = repair_text
        self.reject_after_repair = reject_after_repair
        self.calls = []
        self.verify_prompts = []

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        msg = str((messages or [{}])[-1].get("content") or "")
        self.calls.append((step, msg))
        if step == "temporal_verbalize":
            return self.writer_text
        if step == "temporal_verbalize_repair":
            return self.repair_text if self.repair_text is not None else ""
        if step == "semantic_verify_writer":
            self.verify_prompts.append(msg)
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            answer = am.group(1) if am else ""
            bindings = _bindings_for(answer, self.binding_builder)
            return json.dumps({
                "ok": True,
                "defects": [],
                "segments": [{"text": answer, "claim_ids": ["c1"],
                              "evidence_ids": ["ev-1"],
                              "quotes": _quotes_for_prompt(msg, ["ev-1"])}],
                "numeric_bindings": bindings,
            }, ensure_ascii=False)
        return "{}"


def _envelope(claim_text):
    return tf.TemporalClaimEnvelope(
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


def _run_active(writer_text, claim_text, assertion, binding_builder, *,
                claim_override=None, llm=None,
                evidence_text="Компания снизила выбросы на 10% в 2024 году."):
    claim = claim_override or _claim(claim_text, assertion=assertion)
    env = _envelope(claim_text)
    verdict = tf.TemporalVerdict(
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, assessment_mode="contextual", as_of=1,
        evidence_refs=("ev-1",), uncertainty={},
        parts=({"part_id": "c1", "claim_id": "c1", "text": claim_text,
                "factual_verdict": "supported",
                "evidence_refs": ["ev-1"]},))
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://e/a",
        role=fsp.EVIDENCE_ROLE_SUPPORTS, note="model:support",
        strength="direct", opened=True)
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(ev,),
        citation_ids=("ev-1",))
    row = {"evidence_id": "ev-1", "url": "https://e/a",
           "support": evidence_text,
           "opened": True, "relation": "supports", "claim_part": "c1"}
    llm = llm or _ActiveLLM(writer_text, binding_builder)
    svc = fsvc.FactCheckService(aggregator=None, llm=llm)
    vout = {}
    text = asyncio.run(svc._temporal_verbalize(
        env, verdict, False, "cid", coverage=(cov,), evidence=(row,),
        search_boundary="", verification_out=vout, semantic_assessments=(),
        verification_evidence=(row,)))
    return text, llm, vout


# ── Active path positive variants: no false repair/verified_only ────────────

@pytest.mark.parametrize(
    "label,claim_text,writer_text,assertion",
    [
        ("simple", "Компания снизила выбросы на 10%.",
         "Компания снизила выбросы на 10%.", ASSERTION_10),
        ("own_period", "Компания снизила выбросы на 10% в 2024 году.",
         "В 2024 году компания снизила выбросы на 10%.", ASSERTION_10),
        ("translation", "Компания снизила выбросы на 10%.",
         "The company cut emissions by 10%.", ASSERTION_10),
        ("paraphrase", "Компания снизила выбросы на 10%.",
         "Предприятие сократило выбросы на 10%.", ASSERTION_10),
        ("count_1000",
         "Компания снизила выбросы на 10%, выпустив 1000 автомобилей.",
         "Компания снизила выбросы на 10%, выпустив 1000 автомобилей.",
         ASSERTION_10),
    ])
def test_active_writer_accepts_valid_semantic_variants_without_repair(
        label, claim_text, writer_text, assertion):
    def builder(mid, mention):
        if mention["value"] == "10":
            return _assertion_binding(mid, assertion=assertion)
        if mention["value"] == "2024":
            return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                    "value": 2024, "unit": "year"}
        if mention["value"] == "1000":
            return {"mention_id": mid, "kind": "source_number",
                    "claim_id": "c1", "object": "автомобили",
                    "metric": "количество", "value": 1000,
                    "unit": "", "sign": "=", "period": "2024",
                    "base": "2023"}
        return None

    text, llm, vout = _run_active(
        writer_text, claim_text, assertion, builder)
    steps = [s for s, _ in llm.calls]
    assert steps == ["temporal_verbalize", "semantic_verify_writer"], label
    assert text == writer_text
    assert not vout.get("rejected")
    assert vout.get("blocks")


# ── Active path negative semantic substitutions ─────────────────────────────

@pytest.mark.parametrize(
    "label,claim_text,writer_text,builder",
    [
        ("wrong_currency",
         "Компания снизила выбросы на 10%.",
         "Компания снизила выбросы на 10 долларов.",
         lambda mid, m: _assertion_binding(
             mid, value=10, unit="usd")),
        ("wrong_unit_metric",
         "Длина трассы 1 км.",
         "Длина трассы 1 доллар.",
         lambda mid, m: _assertion_binding(
             mid, assertion=ASSERTION_KM, value=1, unit="usd")),
        ("wrong_object",
         "Компания снизила выбросы на 10%.",
         "Завод снизил выбросы на 10%.",
         lambda mid, m: _assertion_binding(mid, object="Завод")),
        ("wrong_metric",
         "Компания снизила выбросы на 10%.",
         "Компания увеличила доходы на 10%.",
         lambda mid, m: _assertion_binding(mid, metric="доходы")),
        ("wrong_sign",
         "Компания снизила выбросы на 10%.",
         "Компания увеличила выбросы на 10%.",
         lambda mid, m: _assertion_binding(mid, sign="-")),
        ("wrong_period_year",
         "Компания снизила выбросы на 10% в 2024 году.",
         "В 2030 году компания снизила выбросы на 10%.",
         lambda mid, m: (
             {"mention_id": mid, "kind": "period", "claim_id": "c1",
              "value": 2030, "unit": "year"}
             if m["value"] == "2030" else
             _assertion_binding(mid))),
        ("wrong_value",
         "Компания снизила выбросы на 10%.",
         "Компания снизила выбросы на 20%.",
         lambda mid, m: _assertion_binding(mid, value=20)),
    ])
def test_active_writer_rejects_structured_numeric_substitution(
        label, claim_text, writer_text, builder):
    assertion = (ASSERTION_KM if claim_text.startswith("Длина")
                 else ASSERTION_10)
    text, llm, vout = _run_active(
        writer_text, claim_text, assertion, builder)
    steps = [s for s, _ in llm.calls]
    assert "temporal_verbalize_repair" in steps, label
    assert text == ""
    assert vout.get("rejected") is True


def test_active_writer_repair_can_fix_defective_numeric_text():
    good = "Компания снизила выбросы на 10%."
    bad = "Компания снизила выбросы на 10 долларов."

    class RepairLLM(_ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "temporal_verbalize_repair":
                self.calls.append((step, ""))
                return good
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                am = re.search(r"<answer_text>(.*?)</answer_text>",
                               msg, re.S)
                answer = am.group(1) if am else ""
                bindings = _bindings_for(
                    answer,
                    lambda mid, m: _assertion_binding(mid))
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": _quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": bindings,
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = RepairLLM(bad, lambda mid, m: _assertion_binding(mid))
    text, llm, vout = _run_active(
        bad, "Компания снизила выбросы на 10%.", ASSERTION_10, None, llm=llm)
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer",
        "temporal_verbalize_repair", "semantic_verify_writer"]
    assert text == good
    assert not vout.get("rejected")


# ── Pure structural attestation validator ───────────────────────────────────

def test_validator_accepts_translation_paraphrase_period_and_count():
    claims = (_claim(
        "Компания снизила выбросы на 10% в 2024 году.", assertion=ASSERTION_10),)
    # translation + own period year
    text = "In 2024 the company cut emissions by 10%."
    bindings = [
        {"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
         "value": 2024, "unit": "year"},
        _assertion_binding("nm-2"),
    ]
    ok, defects = sem.validate_writer_numeric_attestation(
        text, bindings, claims=claims, allowed_claim_ids={"c1"})
    assert ok, defects
    # paraphrase
    text2 = "Предприятие сократило выбросы на 10%."
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        text2, [_assertion_binding("nm-1")], claims=claims)
    assert ok2, defects2
    # bare 1000 count literally present in claim text
    claim_count = _claim(
        "Компания снизила выбросы на 10%, выпустив 1000 автомобилей.",
        assertion=ASSERTION_10)
    text3 = claim_count.text
    bindings3 = [
        _assertion_binding("nm-1"),
        {"mention_id": "nm-2", "kind": "source_number", "claim_id": "c1",
         "object": "автомобили", "metric": "количество", "value": 1000,
         "unit": "", "sign": "="},
    ]
    ok3, defects3 = sem.validate_writer_numeric_attestation(
        text3, bindings3, claims=(claim_count,))
    assert ok3, defects3
    # count absent from verified claim/evidence must reject
    bad_bindings = [dict(bindings3[0]),
                    {**bindings3[1], "mention_id": "nm-2", "value": 2000}]
    text4 = "Компания снизила выбросы на 10%, выпустив 2000 автомобилей."
    ok4, defects4 = sem.validate_writer_numeric_attestation(
        text4, bad_bindings, claims=(claim_count,))
    assert not ok4 and any("source" in d["detail"] for d in defects4)


def test_validator_unit_conversion_and_structured_mismatches():
    claims = (_claim("Длина трассы 1 км.", assertion=ASSERTION_KM),)
    ok, defects = sem.validate_writer_numeric_attestation(
        "Длина трассы 1000 м.",
        [_assertion_binding("nm-1", assertion=ASSERTION_KM,
                            value=1000, unit="м")],
        claims=claims)
    assert ok, defects
    bad, defects_bad = sem.validate_writer_numeric_attestation(
        "Длина трассы 2000 м.",
        [_assertion_binding("nm-1", assertion=ASSERTION_KM,
                            value=2000, unit="м")],
        claims=claims)
    assert not bad
    detail = " ".join(d["detail"] for d in defects_bad)
    assert "value_unit_mismatch" in detail
    # foreign object/metric/sign/period/base/unit all rejected structurally
    for field, value in (("object", "Завод"), ("metric", "цены"),
                         ("sign", "-"), ("period", "2030"),
                         ("base", "2020"), ("unit", "usd")):
        bindings = [_assertion_binding(
            "nm-1", assertion=ASSERTION_10, **{field: value})]
        ok_case, defects_case = sem.validate_writer_numeric_attestation(
            "Компания снизила выбросы на 10%.",
            bindings, claims=(_claim(assertion=ASSERTION_10),))
        assert not ok_case, field
        assert any("mismatch" in d["detail"] for d in defects_case), field


def test_validator_operation_operands_and_foreign_ids():
    computed = {
        "object": "разница", "metric": "проценты", "value": 2,
        "unit": "%", "sign": "+", "period": "2024", "base": "2024",
        "operands": [{"value": 12}, {"value": 10}],
        "operation": "subtract",
    }
    claim = _claim("Разница составила 2%.", assertion=computed)
    good_binding = {
        "mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
        "assertion_id": "c1:a0",
        **{k: computed[k] for k in
           ("object", "metric", "value", "unit", "sign", "period", "base")},
        "operands": [{"value": 12}, {"value": 10}],
        "operation": "subtract",
    }
    ok, defects = sem.validate_writer_numeric_attestation(
        "Разница составила 2%.", [good_binding], claims=(claim,))
    assert ok, defects
    bad_op = {**good_binding,
              "operands": [{"value": 10}, {"value": 12}]}
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Разница составила 2%.", [bad_op], claims=(claim,))
    assert not ok2 and any("operands" in d["detail"] for d in defects2)
    bad_compute = {**good_binding, "value": 20, "operands": [
        {"value": 10}, {"value": 12}]}
    ok3, defects3 = sem.validate_writer_numeric_attestation(
        "Разница составила 20%.", [bad_compute], claims=(claim,))
    assert not ok3
    # foreign IDs / missing attestation
    foreign = {**good_binding, "claim_id": "c9"}
    ok4, defects4 = sem.validate_writer_numeric_attestation(
        "Разница составила 2%.", [foreign], claims=(claim,))
    assert not ok4 and any("foreign" in d["detail"] for d in defects4)
    ok5, defects5 = sem.validate_writer_numeric_attestation(
        "Разница составила 2%.", [], claims=(claim,),
        require_all=True)
    assert not ok5 and any("no verified binding" in d["detail"]
                           for d in defects5)


def test_validator_measurement_requires_unit_metric_and_scope():
    metric = cs.MetricResult(
        metric_id="cs:deadbeef1234", status=cs.STATUS_OK, value=42,
        unit="messages", query_spec_hash="h", human_label="сообщений: 42",
        scope={"chat_id": CHAT}, coverage=cs.COVERAGE_KNOWN_COMPLETE,
        time_bounds={}, data_as_of=1760900000, watermark={})
    base_binding = {
        "mention_id": "nm-1", "kind": "measurement",
        "measurement_id": "cs:deadbeef1234", "value": 42,
        "unit": "messages", "scope_key": f"chat:{CHAT}",
    }
    ok, defects = sem.validate_writer_numeric_attestation(
        "42 сообщения", [base_binding],
        metric_results=(metric,), require_all=True)
    assert ok, defects
    for text, binding in [
        ("42 доллара", {**base_binding, "unit": "usd"}),
        ("42 километра", {**base_binding, "unit": "km"}),
        ("42% акций", {**base_binding, "unit": "%"}),
        ("43 сообщения", {**base_binding, "value": 43}),
        ("42 сообщения", {**base_binding, "measurement_id": "cs:other"}),
        ("42 сообщения", {**base_binding, "scope_key": "chat:1"}),
        ("42 сообщения", {**base_binding, "metric": "курс доллара"}),
    ]:
        bad, defects_bad = sem.validate_writer_numeric_attestation(
            text, [binding], metric_results=(metric,), require_all=True)
        assert not bad, (text, binding)
    # unit mismatch against the writer's mention is also rejected when the
    # model tries to attach the measurement unit to a foreign currency text
    bad, _ = sem.validate_writer_numeric_attestation(
        "42 доллара", [base_binding],
        metric_results=(metric,), require_all=True)
    assert not bad


def test_validator_source_number_from_full_evidence_and_period():
    claim = sem.SemanticClaim("c1", "Тезис.")
    rows = ({"evidence_id": "ev-1", "url": "https://e/a", "opened": True,
             "support": "x" * 600 + " TAIL_ONE",
             "published_at": 1735689600},   # 2025-01-01 UTC
            {"evidence_id": "ev-2", "url": "https://e/b", "opened": True,
             "support": "SECOND_SUPPORT 500 штук 2025",
             "published_at": 1735689600})
    ok, defects = sem.validate_writer_numeric_attestation(
        "500 штук за 2025 год.",
        [
            {"mention_id": "nm-1", "kind": "source_number",
             "evidence_id": "ev-2", "object": "штуки",
             "metric": "количество", "value": 500, "unit": "count"},
            {"mention_id": "nm-2", "kind": "period",
             "evidence_id": "ev-2", "value": 2025, "unit": "year"},
        ],
        claims=(claim,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1", "ev-2"}, require_all=True)
    assert ok, defects
    bad, _ = sem.validate_writer_numeric_attestation(
        "500 штук за 2030 год.",
        [
            {"mention_id": "nm-1", "kind": "source_number",
             "evidence_id": "ev-2", "object": "штуки",
             "metric": "количество", "value": 500, "unit": "count"},
            {"mention_id": "nm-2", "kind": "period",
             "evidence_id": "ev-2", "value": 2030, "unit": "year"},
        ],
        claims=(claim,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1", "ev-2"}, require_all=True)
    assert not bad
    unlinked, defects_unlinked = sem.validate_writer_numeric_attestation(
        "500 штук",
        [{"mention_id": "nm-1", "kind": "source_number",
          "evidence_id": "ev-2", "object": "штуки",
          "metric": "количество", "value": 500, "unit": "count"}],
        claims=(claim,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1", "ev-2"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not unlinked and any(
        "not linked" in d["detail"] for d in defects_unlinked)


# ── B2: full verification payload includes remainder evidence tails ─────────

def test_active_verify_payload_includes_full_evidence_remainder_and_caveats():
    captured = {}

    class CaptureLLM:
        def __init__(self):
            self.calls = []

        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            msg = str((messages or [{}])[-1].get("content") or "")
            self.calls.append((step, msg))
            if step == "semantic_verify_writer":
                captured["msg"] = msg
                am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
                answer = am.group(1) if am else ""
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": _quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": [],
                }, ensure_ascii=False)
            return "Ответ."

    llm = CaptureLLM()
    claim = sem.SemanticClaim("c1", "A")
    env = _envelope("A")
    verdict = tf.TemporalVerdict(
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, assessment_mode="contextual", as_of=1,
        evidence_refs=("ev-1", "ev-2"),
        uncertainty={"search_boundary": "CAVEAT_BOUNDARY", "other": "CAVEAT"},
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
    assert len(delivery.rows) == 1 and len(delivery.all_rows) == 2
    assert "TAIL_ONE" in str(delivery.rows[0].get("support_full"))
    vout = {}
    svc = fsvc.FactCheckService(aggregator=None, llm=llm)
    text = asyncio.run(svc._temporal_verbalize(
        env, verdict, False, "cid", coverage=(cov,),
        evidence=delivery.rows, search_boundary="BOUNDARY",
        verification_out=vout, semantic_assessments=(),
        verification_evidence=tuple(delivery.all_rows)))
    assert text == "Ответ."
    assert not vout.get("rejected")
    msg = captured["msg"]
    assert "TAIL_ONE" in msg
    assert "SECOND_SUPPORT_TAIL" in msg
    assert "CAVEAT_BOUNDARY" in msg and "CAVEAT" in msg
    assert "BOUNDARY" in msg
    ev_json = json.loads(re.search(
        r"<evidence>(.*?)</evidence>", msg, re.S).group(1))
    assert {r["evidence_id"] for r in ev_json} == {"ev-1", "ev-2"}
    assert any("SECOND_SUPPORT_TAIL" in r["support"] for r in ev_json)
    assert any("TAIL_ONE" in r["support"] for r in ev_json)


def test_active_writer_rejects_currency_symbols_unknown_units_and_pp():
    assertion = ASSERTION_10
    for writer_text in (
            "Компания снизила выбросы на $10.",
            "Компания снизила выбросы на €10.",
            "Компания снизила выбросы на 10 ₽.",
            "Компания снизила выбросы на 10 футов.",
            "Компания снизила выбросы на 10 процентных пунктов.",
            "Компания снизила выбросы на 10 п.п.",
    ):
        text, llm, vout = _run_active(
            writer_text,
            "Компания снизила выбросы на 10% в 2024 году.",
            assertion,
            lambda mid, m: _assertion_binding(mid, assertion=assertion))
        assert text == "", writer_text
        assert "temporal_verbalize_repair" in [s for s, _ in llm.calls], (
            writer_text)
        assert vout.get("rejected") is True, writer_text


def test_numeric_unit_mentions_parse_prefix_suffix_currency_and_pp():
    assert sem.numeric_mentions("$10")[0]["unit"] == "$"
    assert sem.numeric_mentions("€10")[0]["unit"] == "€"
    assert sem.numeric_mentions("₽10")[0]["unit"] == "₽"
    assert sem.numeric_mentions("10 ₽")[0]["unit"] == "₽"
    assert sem._unit_canon("$") == "usd"
    assert sem._unit_canon("€") == "eur"
    assert sem._unit_canon("₽") == "rub"
    assert sem._unit_canon("%") == "%"
    assert sem._unit_canon("процентных пунктов") == "pp"
    assert sem._unit_canon("процентных") != "%"
    assert sem._unit_canon("п.п.") == "pp"
    # dates are formal dates, never attached to a following unit-like word
    for text in ("18.12.2026 доллар", "18.12.2026 года"):
        mention = sem.numeric_mentions(text)[0]
        assert mention["is_date"] is True and mention["unit"] == ""


def test_validator_accepts_prefix_currency_and_pp_against_matching_assertion():
    usd = {**ASSERTION_10, "unit": "usd"}
    pp = {**ASSERTION_10, "unit": "pp"}
    claim_usd = _claim("Компания снизила выбросы на $10.", assertion=usd)
    claim_pp = _claim("Компания снизила выбросы на 10 п.п.", assertion=pp)
    ok, defects = sem.validate_writer_numeric_attestation(
        "Компания снизила выбросы на $10.",
        [_assertion_binding("nm-1", assertion=usd)], claims=(claim_usd,))
    assert ok, defects
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Компания снизила выбросы на 10 процентных пунктов.",
        [_assertion_binding("nm-1", assertion=pp)], claims=(claim_pp,))
    assert ok2, defects2


def _active_date_builder(mid, mention):
    if mention["value"] == "83.2852":
        return _assertion_binding(
            mid, assertion={
                "object": "Курс", "metric": "доллар", "value": 83.2852,
                "unit": "rub", "sign": "=", "period": "18.12.2026",
                "base": "18.12.2026"})
    if mention["value"] == "18.12.2026":
        return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                "value": "18.12.2026", "unit": ""}
    return None


@pytest.mark.parametrize("writer_text", [
    "На 18.12.2026 доллар стоит 83,2852 рубля.",
    "18.12.2026 года курс 83,2852 рубля.",
    "18.12.2026: доллар стоит 83,2852 рубля.",
])
def test_active_writer_accepts_formal_dates_followed_by_unit_words(writer_text):
    assertion = {"object": "Курс", "metric": "доллар", "value": 83.2852,
                 "unit": "rub", "sign": "=", "period": "18.12.2026",
                 "base": "18.12.2026"}
    claim_text = "Курс доллара на 18.12.2026 — 83,2852 рубля."
    text, llm, vout = _run_active(
        writer_text, claim_text, assertion, _active_date_builder)
    assert text == writer_text
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]
    assert not vout.get("rejected")


def _active_sign_builder(assertion):
    def build(mid, mention):
        if mention["value"] in ("10", "-10"):
            return _assertion_binding(mid, assertion=assertion)
        if mention["value"] == "2024":
            return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                    "value": 2024, "unit": "year"}
        return None
    return build


@pytest.mark.parametrize("assertion,writer_text", [
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на 10% в 2024 году."),
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на -10% в 2024 году."),
    ({**ASSERTION_10, "value": -10, "sign": "-"},
     "Компания сократила выбросы на 10% в 2024 году."),
    ({**ASSERTION_10, "value": -10, "sign": "-"},
     "Компания сократила выбросы на -10% в 2024 году."),
])
def test_active_writer_normalizes_magnitude_sign_and_negative_literal(
        assertion, writer_text):
    claim_text = "Компания сократила выбросы на 10% в 2024 году."
    text, llm, vout = _run_active(
        writer_text, claim_text, assertion,
        _active_sign_builder(assertion))
    assert text == writer_text
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]
    assert not vout.get("rejected")


def test_active_writer_rejects_negative_literal_under_positive_sign():
    writer_text = "Компания увеличила выбросы на -10% в 2024 году."
    text, llm, vout = _run_active(
        writer_text,
        "Компания увеличила выбросы на 10% в 2024 году.",
        ASSERTION_10,
        _active_sign_builder(ASSERTION_10))
    assert text == ""
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert vout.get("rejected") is True


def test_active_writer_rejects_foreign_date_period():
    assertion = {"object": "Курс", "metric": "доллар", "value": 83.2852,
                 "unit": "rub", "sign": "=", "period": "18.12.2026",
                 "base": "18.12.2026"}
    writer_text = "На 19.12.2026 доллар стоит 83,2852 рубля."

    def builder(mid, mention):
        if mention["value"] == "83.2852":
            return _assertion_binding(mid, assertion=assertion)
        if mention["value"] == "19.12.2026":
            return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                    "value": "19.12.2026", "unit": ""}
        return None

    text, llm, vout = _run_active(
        writer_text,
        "Курс доллара на 18.12.2026 — 83,2852 рубля.",
        assertion, builder)
    assert text == ""
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert vout.get("rejected") is True


def test_combined_unit_parsing_and_canonical_equivalence():
    assert sem._unit_canon("$ млрд") == sem._unit_canon("млрд долларов")
    assert sem._unit_canon("$ млрд") == sem._unit_canon("млрд $")
    assert sem._unit_canon("$ млрд") == sem._unit_canon("$ billion")
    assert sem._unit_canon("$ млрд") == sem._unit_canon("billion USD")
    assert sem._unit_canon("$ млрд") == sem._unit_canon("usd млрд")
    assert sem._unit_canon("$ млрд") != sem._unit_canon("млрд")
    assert sem._unit_canon("$ млрд") != sem._unit_canon("€ млрд")
    assert sem._unit_canon("$ млрд") != sem._unit_canon("$ млн")
    assert sem._unit_canon("billion") == sem._unit_canon("млрд")
    assert sem._unit_canon("usd") == sem._unit_canon("$")
    assert sem.numeric_mentions("658 млрд $")[0]["unit"] == "млрд $"
    assert sem.numeric_mentions("658 млрд долларов")[0]["unit"] == "млрд долларов"
    assert sem.numeric_mentions("$658 billion")[0]["unit"] == "$ billion"
    assert sem.numeric_mentions("658 billion USD")[0]["unit"] == "billion usd"


@pytest.mark.parametrize("writer_text", [
    "Компания оценила проект в $658 млрд.",
    "Компания оценила проект в 658 млрд $.",
    "Компания оценила проект в 658 млрд долларов.",
    "Компания оценила проект в $658 billion.",
    "Компания оценила проект в 658 billion USD.",
])
def test_active_writer_accepts_same_currency_scale_paraphrases(writer_text):
    assertion = {"object": "Проект", "metric": "стоимость",
                 "value": 658, "unit": "$ млрд", "sign": "=",
                 "period": "2026", "base": "2026"}
    text, llm, vout = _run_active(
        writer_text,
        "Проект стоит $658 млрд.",
        assertion,
        lambda mid, m: _assertion_binding(mid, assertion=assertion))
    assert text == writer_text
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]
    assert not vout.get("rejected")


@pytest.mark.parametrize("assertion_unit,writer_text", [
    ("млрд", "Компания оценила проект в 658 млрд $."),
    ("млрд", "Компания оценила проект в 658 млрд долларов."),
    ("$ млрд", "Компания оценила проект в 658 млрд €."),
    ("$ млрд", "Компания оценила проект в 658 млн долларов."),
    ("$ млрд", "Компания оценила проект в 658 млрд рублей."),
    ("usd", "Компания оценила проект в $658 млрд."),
    ("billion", "Компания оценила проект в $658 млрд."),
])
def test_active_writer_rejects_added_or_changed_currency_scale(
        assertion_unit, writer_text):
    assertion = {"object": "Проект", "metric": "стоимость",
                 "value": 658, "unit": assertion_unit, "sign": "=",
                 "period": "2026", "base": "2026"}
    text, llm, vout = _run_active(
        writer_text,
        "Проект стоит $658 млрд.",
        assertion,
        lambda mid, m: _assertion_binding(mid, assertion=assertion))
    assert text == ""
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert vout.get("rejected") is True


@pytest.mark.parametrize("assertion,writer_text,accepted", [
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на +10% в 2024 году.", False),
    (ASSERTION_10,
     "Компания увеличила выбросы на −10% в 2024 году.", False),
    (ASSERTION_10,
     "Компания увеличила выбросы на минус 10% в 2024 году.", False),
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на −10% в 2024 году.", True),
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на минус 10% в 2024 году.", True),
    ({**ASSERTION_10, "sign": "-"},
     "Компания сократила выбросы на плюс 10% в 2024 году.", False),
    (ASSERTION_10,
     "Компания увеличила выбросы на +10% в 2024 году.", True),
    (ASSERTION_10,
     "Компания увеличила выбросы на плюс 10% в 2024 году.", True),
])
def test_active_writer_all_sign_forms(assertion, writer_text, accepted):
    claim_text = "Компания сократила выбросы на 10% в 2024 году."
    text, llm, vout = _run_active(
        writer_text, claim_text, assertion,
        _active_sign_builder(assertion))
    if accepted:
        assert text == writer_text
        assert [s for s, _ in llm.calls] == [
            "temporal_verbalize", "semantic_verify_writer"]
        assert not vout.get("rejected")
    else:
        assert text == ""
        assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
        assert vout.get("rejected") is True


def test_iso_date_is_single_formal_date_token_and_active_period():
    mentions = sem.numeric_mentions("На 2026-12-18 доллар стоит 83,2852 рубля.")
    assert [m["raw"] for m in mentions] == ["2026-12-18", "83,2852"]
    assert mentions[0]["is_date"] is True and mentions[0]["unit"] == ""
    assertion = {"object": "Курс", "metric": "доллар", "value": 83.2852,
                 "unit": "rub", "sign": "=", "period": "2026-12-18",
                 "base": "2026-12-18"}

    def builder(mid, mention):
        if mention["value"] == "83.2852":
            return _assertion_binding(mid, assertion=assertion)
        if mention["value"] == "2026-12-18":
            return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                    "value": "2026-12-18", "unit": ""}
        return None

    writer = "На 2026-12-18 доллар стоит 83,2852 рубля."
    text, llm, vout = _run_active(
        writer, "Курс доллара на 2026-12-18 — 83,2852 рубля.",
        assertion, builder)
    assert text == writer
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]
    assert not vout.get("rejected")


def test_active_writer_rejects_foreign_iso_date_period():
    assertion = {"object": "Курс", "metric": "доллар", "value": 83.2852,
                 "unit": "rub", "sign": "=", "period": "2026-12-18",
                 "base": "2026-12-18"}
    writer_text = "На 2026-12-19 доллар стоит 83,2852 рубля."

    def builder(mid, mention):
        if mention["value"] == "83.2852":
            return _assertion_binding(mid, assertion=assertion)
        if mention["value"] == "2026-12-19":
            return {"mention_id": mid, "kind": "period", "claim_id": "c1",
                    "value": "2026-12-19", "unit": ""}
        return None

    text, llm, vout = _run_active(
        writer_text,
        "Курс доллара на 2026-12-18 — 83,2852 рубля.",
        assertion, builder)
    assert text == ""
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert vout.get("rejected") is True

@pytest.mark.parametrize(
    "label,claim_text,writer_text,assertion,evidence_text",
    [
        ("wrong_subject",
         "Компания снизила выбросы на 10% в 2024 году.",
         "Завод повысил инфляцию на 10%.", ASSERTION_10, None),
        ("wrong_negative_sign",
         "Компания снизила выбросы на 10% в 2024 году.",
         "Компания снизила выбросы на -10%.", ASSERTION_10, None),
        ("foreign_evidence_number",
         "Компания снизила выбросы на 10% в 2024 году.",
         "Завод снизил цены на 99%.", ASSERTION_10,
         "Другой завод снизил цены на 99%."),
        ("computed_wrong_operand",
         "12% минус 10% равно 2%.",
         "Разница составила 12%.", {
             "object": "разница", "metric": "проценты", "value": 2,
             "unit": "%", "sign": "+",
             "operands": [{"value": 12}, {"value": 10}],
             "operation": "subtract"}, None),
    ])
def test_active_writer_unbound_mentions_reject_bypass_cases(
        label, claim_text, writer_text, assertion, evidence_text):
    kwargs = {}
    if evidence_text is not None:
        kwargs["evidence_text"] = evidence_text
    text, llm, vout = _run_active(
        writer_text, claim_text, assertion,
        lambda mid, m: None, **kwargs)
    steps = [s for s, _ in llm.calls]
    assert "temporal_verbalize_repair" in steps, label
    assert text == "", label
    assert vout.get("rejected") is True, label


def test_active_writer_own_unbound_year_accepted_without_repair():
    assertion = {"kind": "year", "value": 1984}
    text, llm, vout = _run_active(
        "Событие состоялось в 1984 году.",
        "Событие состоялось в 1984 году.",
        assertion, lambda mid, m: None)
    steps = [s for s, _ in llm.calls]
    assert steps == ["temporal_verbalize", "semantic_verify_writer"]
    assert text == "Событие состоялось в 1984 году."
    assert not vout.get("rejected")
