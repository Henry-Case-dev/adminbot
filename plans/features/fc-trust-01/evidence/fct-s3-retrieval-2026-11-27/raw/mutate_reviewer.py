import json, shutil, subprocess, sys, os
ROOT = r"C:\Users\main\AppData\Local\Temp\opencode\s3mut"
PL = os.path.join(ROOT, "services", "factcheck_planner.py")
AG = os.path.join(ROOT, "services", "search_aggregator.py")
PY = r"C:\Code\Python\adminbot\.venv\Scripts\python.exe"

MUT = [
 ("M-S3-01 require_anchor=False", "planner", [("        require_anchor=True)", "        require_anchor=False)")],
   ["tests/test_fc_trust_retrieval.py::test_word_overlap_only_pack_is_not_evidence_end_to_end"]),
 ("M-S3-02 hard low-overlap discard", "aggregator", [("        if low_overlap is not None:", "        if False:")],
   ["tests/test_fc_trust_retrieval.py::test_low_overlap_pack_returns_instead_of_hard_failure"]),
 ("M-S3-03 rejected candidate back into model text", "planner", [(
     "            if recall_role == RECALL_ROLE_OFF_TOPIC:\n                counters[\"off_topic\"] += 1",
     "            if recall_role == RECALL_ROLE_OFF_TOPIC:\n                run.kept_candidates.append(cand)\n                counters[\"off_topic\"] += 1")],
   ["tests/test_fc_trust_retrieval.py::test_rejected_candidate_absent_when_others_accepted",
    "tests/test_fc_trust_retrieval.py::test_off_topic_candidates_do_not_reach_model_or_evidence"]),
 ("M-S3-04 provider date lost", "planner", [("        cleaned, stamp = extract_publication_date(block)",
     "        cleaned, stamp = block, None")],
   ["tests/test_fc_trust_retrieval.py::test_provider_date_is_structured_and_not_in_support"]),
 ("M-S3-05 invented date when unknown", "planner", [("            published_at=stamp,",
     "            published_at=stamp or 1561939200,")],
   ["tests/test_fc_trust_retrieval.py::test_missing_date_is_unknown_and_never_invented"]),
 ("M-S3-06 rate_limit collapsed into provider_error", "aggregator", [("        return \"rate_limit\"",
     "        return \"provider_error\"")],
   ["tests/test_fc_trust_retrieval.py::test_level_failure_reason_rate_limit_is_distinct",
    "tests/test_fc_trust_retrieval.py::test_rate_limit_is_distinct_from_provider_error"]),
 ("M-S3-08 capped claim reported as no sources", "planner", [(
     "    if run.budget_hit:\n        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RESOURCE_LIMIT",
     "    if run.budget_hit:\n        return CLAIM_OUTCOME_INSUFFICIENT, CLAIM_STATUS_NO_RELEVANT_SOURCES")],
   ["tests/test_fc_trust_retrieval.py::test_resource_limit_is_not_claim_not_searched"]),
 ("M-S3-12 identical query repeated", "planner", [("        if query.text.lower() in run.attempted_texts:",
     "        if False:")],
   ["tests/test_fc_trust_retrieval.py::test_identical_query_text_is_not_repeated"]),
 ("M-S3-13 stop_reason dropped from summary", "planner", [("            \"stop_reason\": str(self.stop_reason),\n", "")],
   ["tests/test_fc_trust_retrieval.py::test_query_journal_has_claim_intent_purpose_and_outcome"]),
 ("M-S3-16 claim outcome from run-level limit", "planner", [(
     "    if strong_supports and not contradicts and not mismatched:",
     "    if run.budget_hit:\n        outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RESOURCE_LIMIT\n    elif strong_supports and not contradicts and not mismatched:"),
     ("        run.bound = {f\"{i}\": item for i, item in enumerate(remapped)}\n        coverage.append(_finalize_claim(run))",
      "        run.bound = {f\"{i}\": item for i, item in enumerate(remapped)}\n        if resource_limit_hit or global_deadline_hit:\n            run.budget_hit = True\n        coverage.append(_finalize_claim(run))")],
   ["tests/test_fc_trust_retrieval.py::test_claim_with_evidence_keeps_status_under_run_limit"]),
 ("M-S3-09 first paragraph instead of claim passage", "planner", [("    tokens = _claim_anchor_tokens(claim)",
     "    _first = next((w for w in windows if len(w) >= 80), windows[0])\n    return (_first if limit is None else _first[:limit].rstrip()), True\n    tokens = _claim_anchor_tokens(claim)")],
   ["tests/test_fc_trust_retrieval.py::test_claim_specific_passage_not_first_paragraph"]),
 ("M-S3-14 200 chars with anchor cut", "planner", [("_QUERY_MAX_CHARS = 320", "_QUERY_MAX_CHARS = 200"),
     ("        if essence and len(essence) < _QUERY_MAX_CHARS:", "        if False:"),
     ("        text = _cut_on_word_boundary(text, _QUERY_MAX_CHARS)", "        text = text[:_QUERY_MAX_CHARS]")],
   ["tests/test_fc_trust_retrieval.py::test_query_length_keeps_anchor_and_period_on_word_boundary"]),
]

def restore():
    shutil.copyfile(PL + ".pristine", PL)
    shutil.copyfile(AG + ".pristine", AG)

rows = []
for name, target, patches, tests in MUT:
    restore()
    path = PL if target == "planner" else AG
    text = open(path, encoding="utf-8").read()
    ok = True
    for old, new in patches:
        n = text.count(old)
        if n == 0:
            ok = False
            break
        text = text.replace(old, new)
    if not ok:
        rows.append({"mutation": name, "status": "PATCH_NOT_FOUND"})
        continue
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    proc = subprocess.run([PY, "-m", "pytest", "-q", "-x"] + tests, cwd=ROOT,
                          capture_output=True, text=True)
    tail = (proc.stdout or "").strip().splitlines()[-1:] 
    rows.append({"mutation": name, "status": "KILLED" if proc.returncode != 0 else "SURVIVED",
                 "returncode": proc.returncode, "tail": tail})
restore()
print(json.dumps(rows, ensure_ascii=False, indent=1))
