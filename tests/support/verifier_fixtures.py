"""Controlled verifier fixture helpers for deterministic tests."""
from __future__ import annotations


def attach_test_quotes(payload, msg):
    """Attach exact support quotes to controlled verifier fixture segments."""
    import json as _json
    import re as _re
    if not isinstance(payload, dict):
        return payload
    try:
        em = _re.search(r"<evidence>(.*?)</evidence>", str(msg or ""), _re.S)
        rows = _json.loads(em.group(1)) if em else []
        support = {str(r.get("evidence_id")): str(r.get("support") or "")
                   for r in rows if isinstance(r, dict)}
        vm = _re.search(r"<verified_claims>(.*?)</verified_claims>",
                        str(msg or ""), _re.S)
        claims = _json.loads(vm.group(1)) if vm else []
        linked = []
        for row in claims if isinstance(claims, list) else []:
            if isinstance(row, dict):
                for eid in row.get("linked_evidence_ids") or ():
                    if str(eid) and str(eid) not in linked:
                        linked.append(str(eid))
        for seg in payload.get("segments") or ():
            if not isinstance(seg, dict) or seg.get("non_factual"):
                continue
            if seg.get("quotes"):
                continue
            eids = [str(x) for x in (seg.get("evidence_ids") or ())]
            if not eids:
                eids = list(linked)
            quotes = []
            for eid in eids:
                text = support.get(eid, "").strip()
                if text:
                    quotes.append({"evidence_id": eid, "quote": text[:300]})
            if quotes:
                seg["quotes"] = quotes
    except Exception:
        pass
    return payload
