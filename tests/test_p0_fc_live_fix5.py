"""P0 live-fix5 regressions: calculation operand attestations must be accepted
with a valid computed result binding while preserving strict wrong-result,
wrong-operand, sign/unit/foreign-claim checks.

Generic synthetic inputs only; no scenario-specific entities/dates.
"""
from __future__ import annotations

import json
import re

from services import factcheck_semantics as sem


ASSERTION_CALC = {
    "kind": "calculation", "object": "разница", "metric": "проценты",
    "value": 2, "unit": "%", "sign": "+",
    "operands": [{"value": 12}, {"value": 10}],
    "operation": "subtract",
}
CLAIM_TEXT = "12% минус 10% равно 2%."


def _calc_claim(claim_id="c1", text=CLAIM_TEXT, assertion=None):
    row = dict(assertion or ASSERTION_CALC)
    row.update({"valid": True, "problems": []})
    return sem.SemanticClaim(claim_id, text, numeric_assertions=(row,))


def _rows():
    return ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True, "support": CLAIM_TEXT},)


def _result_binding(mid="nm-3", **overrides):
    row = {
        "mention_id": mid, "kind": "assertion", "claim_id": "c1",
        "assertion_id": "c1:a0", "object": "разница", "metric": "проценты",
        "value": 2, "unit": "%", "sign": "+",
        "operands": [{"value": 12}, {"value": 10}],
        "operation": "subtract", "period": "", "base": "",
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


def _validate(text, bindings, *, claim=None, rows=None, allowed_claims=None,
              allowed_evidence_ids=None, claim_evidence_map=None):
    return sem.validate_writer_numeric_attestation(
        text, bindings, claims=(claim or _calc_claim(),),
        evidence_rows=rows if rows is not None else _rows(),
        allowed_claim_ids=allowed_claims or {"c1"},
        allowed_evidence_ids=allowed_evidence_ids or {"ev-1"},
        claim_evidence_map=(claim_evidence_map
                            if claim_evidence_map is not None
                            else {"c1": {"ev-1"}}),
        require_all=True)


def test_correct_calculation_explanation_with_operand_bindings_accepted():
    bindings = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, 10),
        _result_binding("nm-3"),
    ]
    ok, defects = _validate(CLAIM_TEXT, bindings)
    assert ok, defects
    # source_number + explicit operand reference is also accepted.
    src = [
        _operand_binding("nm-1", 0, 12, kind="source_number",
                         object="разница"),
        _operand_binding("nm-2", 1, 10, kind="source_number",
                         object="разница"),
        _result_binding("nm-3"),
    ]
    ok2, defects2 = _validate(CLAIM_TEXT, src)
    assert ok2, defects2


def test_correct_english_and_paraphrase_and_reordered_operands():
    english = "12% minus 10% equals 2%."
    bindings = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, 10),
        _result_binding("nm-3"),
    ]
    ok, defects = _validate(english, bindings,
                            claim=_calc_claim(text=english))
    assert ok, defects
    # Operands mentioned in reverse order still reference their exact index.
    reordered = "10% вычли из 12%, получилось 2%."
    rb = [
        _operand_binding("nm-1", 1, 10),
        _operand_binding("nm-2", 0, 12),
        _result_binding("nm-3"),
    ]
    ok2, defects2 = _validate(reordered, rb,
                              claim=_calc_claim(text=reordered))
    assert ok2, defects2
    # Paraphrase with negative binary operator and plural unit form.
    ru_words = "12 процентов минус 10 процентов равно 2 процента."
    wb = [
        _operand_binding("nm-1", 0, 12, unit="процентов"),
        _operand_binding("nm-2", 1, 10, unit="процентов"),
        _result_binding("nm-3", unit="процента"),
    ]
    ok3, defects3 = _validate(ru_words, wb,
                              claim=_calc_claim(text=ru_words))
    assert ok3, defects3


def test_operand_validation_rejects_wrong_operand_unit_sign_operation_ids():
    base = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, 10),
        _result_binding("nm-3"),
    ]
    cases = [
        # wrong operand value (11 vs expected 12)
        ("11% минус 10% равно 2%.",
         [_operand_binding("nm-1", 0, 11), base[1], base[2]]),
        # wrong unit
        (CLAIM_TEXT,
         [_operand_binding("nm-1", 0, 12, unit="usd"), base[1], base[2]]),
        # wrong sign for positive operand
        (CLAIM_TEXT,
         [_operand_binding("nm-1", 0, 12, sign="-"), base[1], base[2]]),
        # wrong operation context
        (CLAIM_TEXT,
         [_operand_binding("nm-1", 0, 12, operation="add"),
          base[1], base[2]]),
        # missing assertion_id
        (CLAIM_TEXT,
         [{k: v for k, v in base[0].items() if k != "assertion_id"},
          base[1], base[2]]),
        # foreign claim
        (CLAIM_TEXT,
         [_operand_binding("nm-1", 0, 12, claim_id="cX"),
          base[1], base[2]]),
        # out-of-range operand index
        (CLAIM_TEXT,
         [_operand_binding("nm-1", 5, 12), base[1], base[2]]),
    ]
    for text, bindings in cases:
        ok, defects = _validate(text, bindings)
        assert not ok and defects, (text, bindings)


def test_operand_cannot_substitute_result_or_pass_without_result_binding():
    # Operand 12 used as the computed result sentence without a result binding.
    wrong_result = "Разница составила 12%."
    only_operand = [_operand_binding("nm-1", 0, 12)]
    ok, defects = _validate(wrong_result, only_operand,
                            claim=_calc_claim(text=wrong_result))
    assert not ok and defects
    # Even a syntactically valid operand explanation lacks the required
    # explicit computed result assertion binding.
    operands_only = [
        _operand_binding("nm-1", 0, 12),
        _operand_binding("nm-2", 1, 10),
    ]
    ok2, defects2 = _validate(CLAIM_TEXT, operands_only)
    assert not ok2 and any(
        "computed result assertion binding" in d["detail"]
        for d in defects2), defects2
    # Wrong computed result assertion binding still rejects.
    wrong_assert = [_result_binding("nm-1", value=12)]
    ok3, defects3 = _validate("Разница составила 12%.",
                              wrong_assert,
                              claim=_calc_claim(text="Разница составила 12%."))
    assert not ok3 and defects3
    # Correct result-only phrase remains accepted.
    result_only = [_result_binding("nm-1")]
    ok4, defects4 = _validate("Разница составила 2%.",
                              result_only,
                              claim=_calc_claim(text="Разница составила 2%."))
    assert ok4, defects4


def test_wrong_12_result_source_number_substitution_still_rejected():
    claim = _calc_claim()
    text = "Разница составила 12%."
    ok, defects = _validate(
        text, [{"mention_id": "nm-1", "kind": "source_number",
                "claim_id": "c1", "evidence_id": "ev-1",
                "object": "разница", "value": 12, "unit": "%",
                "sign": "="}], claim=claim,
        rows=({"evidence_id": "ev-1", "url": "https://e.test/a",
               "opened": True, "support": CLAIM_TEXT},))
    assert not ok and defects


def _active(writer_text, verifier_payload, claim_text=CLAIM_TEXT,
            assertion=None):
    import tests.test_p0_r05_fc_round4_numeric as r4
    assertion = assertion or ASSERTION_CALC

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
                          lambda mid, m: None, llm=llm)


def test_active_writer_accepts_correct_calculation_explanation_with_operands():
    payload = {
        "ok": True, "defects": [],
        "numeric_bindings": [
            _operand_binding("nm-1", 0, 12),
            _operand_binding("nm-2", 1, 10),
            _result_binding("nm-3"),
        ],
    }
    text, llm, vout = _active(CLAIM_TEXT, payload)
    assert text == CLAIM_TEXT
    assert not vout.get("rejected")
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]


def test_active_writer_rejects_wrong_operand_and_operand_as_result():
    # Wrong operand value (11 vs expected 12).
    bad_operand = {
        "ok": True, "defects": [],
        "numeric_bindings": [
            _operand_binding("nm-1", 0, 11),
            _operand_binding("nm-2", 1, 10),
            _result_binding("nm-3"),
        ],
    }
    text, llm, vout = _active(
        "11% минус 10% равно 2%.", bad_operand,
        claim_text="11% минус 10% равно 2%.")
    assert text == "" and vout.get("rejected") is True
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    # Operand used as result, no result assertion binding.
    operand_as_result = {
        "ok": True, "defects": [],
        "numeric_bindings": [_operand_binding("nm-1", 0, 12)],
    }
    text2, llm2, vout2 = _active(
        "Разница составила 12%.", operand_as_result,
        claim_text="Разница составила 12%.")
    assert text2 == "" and vout2.get("rejected") is True
    assert "temporal_verbalize_repair" in [s for s, _ in llm2.calls]
