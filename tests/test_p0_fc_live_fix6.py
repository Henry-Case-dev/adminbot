"""P0 live-fix6 regressions: formal operator/literal-sign parsing for
calculation operand attestations.

Generic synthetic inputs only; no scenario-specific entities/dates.
"""
from __future__ import annotations

import json
import re

from services import factcheck_semantics as sem


POSITIVE_CALC = {
    "kind": "calculation", "object": "разница", "metric": "проценты",
    "value": 2, "unit": "%", "sign": "+",
    "operands": [{"value": 12}, {"value": 10}],
    "operation": "subtract",
}
SIGNED_CALC = {
    "kind": "calculation", "object": "сумма", "metric": "проценты",
    "value": -5, "unit": "%", "sign": "-",
    "operands": [{"value": 5}, {"value": -10}],
    "operation": "add",
}
POSITIVE_TEXT = "12% минус 10% равно 2%."
LITERAL_NEG_TEXT = "12% и -10% равно 2%."
SIGNED_TEXT = "5% плюс -10% равно -5%."


def _claim(claim_id="c1", text=POSITIVE_TEXT, assertion=None):
    row = dict(assertion or POSITIVE_CALC)
    row.update({"valid": True, "problems": []})
    return sem.SemanticClaim(claim_id, text, numeric_assertions=(row,))


def _rows(text=POSITIVE_TEXT):
    return ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True, "support": text},)


def _result_binding(mid, assertion=None, **overrides):
    assertion = assertion or POSITIVE_CALC
    row = {
        "mention_id": mid, "kind": "assertion", "claim_id": "c1",
        "assertion_id": "c1:a0", "object": assertion["object"],
        "metric": assertion["metric"], "value": assertion["value"],
        "unit": assertion["unit"], "sign": assertion["sign"],
        "operands": [dict(x) for x in assertion["operands"]],
        "operation": assertion["operation"], "period": "", "base": "",
    }
    row.update(overrides)
    return row


def _operand_binding(mid, index, value, **overrides):
    row = {
        "mention_id": mid, "kind": "operand", "claim_id": "c1",
        "assertion_id": "c1:a0", "operand_index": index,
        "value": value, "unit": "%", "sign": "=",
        "operation": "subtract",
    }
    row.update(overrides)
    return row


def _validate(text, bindings, *, claim=None, rows=None):
    return sem.validate_writer_numeric_attestation(
        text, bindings, claims=(claim or _claim(text=text),),
        evidence_rows=rows if rows is not None else _rows(text),
        allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)


def test_literal_negative_operand_cannot_match_positive_operand():
    bindings = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, 10),
        _result_binding("nm-3"),
    ]
    ok, defects = _validate(LITERAL_NEG_TEXT, bindings)
    assert not ok and defects
    # A negative-signed binding for the literal -10 cannot satisfy the
    # positive operand 10 either.
    signed = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, -10, sign="-"),
        _result_binding("nm-3"),
    ]
    ok2, defects2 = _validate(LITERAL_NEG_TEXT, signed)
    assert not ok2 and defects2


def test_binary_minus_operator_still_binds_positive_operands():
    bindings = [
        _operand_binding("nm-1", 0, 12, sign="+", operation="subtract"),
        _operand_binding("nm-2", 1, 10, sign="=", operation="subtract",
                         operator="-"),
        _result_binding("nm-3"),
    ]
    ok, defects = _validate(POSITIVE_TEXT, bindings)
    assert ok, defects
    # Literal negative sign on the subtracted operand contradicts the formal
    # positive literal 10 and rejects.
    bad = [
        bindings[0],
        _operand_binding("nm-2", 1, 10, sign="-", operation="subtract"),
        bindings[2],
    ]
    ok2, defects2 = _validate(POSITIVE_TEXT, bad)
    assert not ok2 and defects2


def test_signed_arithmetic_accepts_negative_operand_and_result():
    bindings = [
        _operand_binding("nm-1", 0, 5, sign="+", operation="add",
                         operator="+"),
        _operand_binding("nm-2", 1, -10, sign="-", operation="add",
                         operator="+"),
        _result_binding("nm-3", SIGNED_CALC),
    ]
    ok, defects = _validate(
        SIGNED_TEXT, bindings, claim=_claim(text=SIGNED_TEXT,
                                            assertion=SIGNED_CALC))
    assert ok, defects
    # Symbolic plus with negative literal also adheres to the formal shape.
    symbol_text = "5% + -10% равно -5%."
    ok2, defects2 = _validate(
        symbol_text, bindings,
        claim=_claim(text=symbol_text, assertion=SIGNED_CALC))
    assert ok2, defects2
    # Wrong literal sign for the negative operand rejects.
    bad = [
        bindings[0],
        _operand_binding("nm-2", 1, -10, sign="=", operation="add",
                         operator="+"),
        bindings[2],
    ]
    ok3, defects3 = _validate(
        SIGNED_TEXT, bad, claim=_claim(text=SIGNED_TEXT,
                                       assertion=SIGNED_CALC))
    assert not ok3 and defects3


def test_operand_bindings_require_mandatory_fields():
    base = [
        _operand_binding("nm-1", 0, 12, sign="+", operation="subtract"),
        _operand_binding("nm-2", 1, 10, sign="=", operation="subtract"),
        _result_binding("nm-3"),
    ]
    for field in ("claim_id", "sign", "operation", "assertion_id",
                  "operand_index", "unit"):
        row = dict(base[0])
        row.pop(field, None)
        ok, defects = _validate(POSITIVE_TEXT, [row, base[1], base[2]])
        assert not ok and defects, field


def _active(writer_text, verifier_payload, *, claim_text,
            assertion=None):
    import tests.test_p0_r05_fc_round4_numeric as r4
    assertion = assertion or POSITIVE_CALC

    class LLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                payload = dict(verifier_payload)
                import tests.test_p0_r05_fc_round4_numeric as _r4
                payload["segments"] = [{
                    "text": answer, "claim_ids": ["c1"],
                    "evidence_ids": ["ev-1"],
                    "quotes": _r4._quotes_for_prompt(msg, ["ev-1"])}]
                return json.dumps(payload, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = LLM(writer_text, lambda mid, m: None)
    return r4._run_active(writer_text, claim_text, assertion,
                          lambda mid, m: None, llm=llm,
                          evidence_text=claim_text)


def test_active_writer_rejects_literal_negative_against_positive_operands():
    payload = {
        "ok": True, "defects": [],
        "numeric_bindings": [
            _operand_binding("nm-1", 0, 12),
            _operand_binding("nm-2", 1, 10),
            _result_binding("nm-3"),
        ],
    }
    text, llm, vout = _active(
        LITERAL_NEG_TEXT, payload, claim_text=LITERAL_NEG_TEXT)
    assert text == "" and vout.get("rejected") is True
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]


def test_active_writer_accepts_signed_arithmetic_explanation():
    payload = {
        "ok": True, "defects": [],
        "numeric_bindings": [
            _operand_binding("nm-1", 0, 5, sign="+", operation="add",
                             operator="+"),
            _operand_binding("nm-2", 1, -10, sign="-", operation="add",
                             operator="+"),
            _result_binding("nm-3", SIGNED_CALC),
        ],
    }
    text, llm, vout = _active(
        SIGNED_TEXT, payload, claim_text=SIGNED_TEXT,
        assertion=SIGNED_CALC)
    assert text == SIGNED_TEXT
    assert not vout.get("rejected")
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]
