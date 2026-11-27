import json, shutil, subprocess, os
ROOT = r"C:\Users\main\AppData\Local\Temp\opencode\r2mut"
PL = os.path.join(ROOT, "services", "factcheck_planner.py")
PY = r"C:\Code\Python\adminbot\.venv\Scripts\python.exe"
MIXED = "tests/test_fc_trust_retrieval.py::test_mixed_attempts_keep_technical_claim_outcome"
MUT = [
 ("M-F1-01 empty/irrelevant again outrank technical (claim)", [(
   "        outcome, detail = _technical_detail(run)\n        if detail == CLAIM_STATUS_SEARCH_NOT_STARTED:",
   "        outcome, detail = _technical_detail(run)\n        if run.empty or run.irrelevant:\n            outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT, CLAIM_STATUS_NO_RELEVANT_SOURCES)\n        elif detail == CLAIM_STATUS_SEARCH_NOT_STARTED:")],
   [MIXED]),
 ("M-F1-02 run-level gate not(empty or irrelevant) restored", [(
   "    elif counters[\"used\"] == 0 and counters[\"provider_failures\"] > 0:",
   "    elif counters[\"used\"] == 0 and counters[\"provider_failures\"] > 0 and not (counters[\"empty\"] or counters[\"irrelevant\"]):")],
   [MIXED]),
 ("M-F1-03 timeout gate not(empty or irrelevant) restored", [(
   "    if run.provider_timeouts:", "    if run.provider_timeouts and not (run.empty or run.irrelevant):")],
   [MIXED]),
 ("M-F1-R1 technical overrides displayable evidence (breaks 5)", [(
   "    if strong_supports and not contradicts and not mismatched:",
   "    if run.attempts and (run.provider_failed or run.provider_timeouts or run.rate_limits):\n        outcome, detail = _technical_detail(run)\n    elif strong_supports and not contradicts and not mismatched:")],
   ["tests/test_fc_trust_retrieval.py::test_claim_with_evidence_keeps_status_under_run_limit",
    "tests/test_fc_trust_retrieval.py::test_displayable_relation_always_has_basis"]),
 ("M-F1-R2 no mapping of no-technical-cause to no_relevant_sources", [(
   "        if detail == CLAIM_STATUS_SEARCH_NOT_STARTED:\n            outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT,\n                               CLAIM_STATUS_NO_RELEVANT_SOURCES)",
   "        if False:\n            outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT,\n                               CLAIM_STATUS_NO_RELEVANT_SOURCES)")],
   ["tests/test_fc_trust_retrieval.py::test_word_overlap_only_pack_is_not_evidence_end_to_end",
    "tests/test_fc_trust_retrieval.py::test_off_topic_candidates_do_not_reach_model_or_evidence"]),
]
def restore():
    shutil.copyfile(PL + ".pristine", PL)
rows = []
for name, patches, tests in MUT:
    restore()
    text = open(PL, encoding="utf-8").read()
    ok = all(text.count(o) > 0 for o, n in patches)
    if not ok:
        rows.append({"mutation": name, "status": "PATCH_NOT_FOUND"}); continue
    for o, n in patches:
        text = text.replace(o, n)
    open(PL, "w", encoding="utf-8", newline="\n").write(text)
    proc = subprocess.run([PY, "-m", "pytest", "-q"] + tests, cwd=ROOT, capture_output=True, text=True)
    tail = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.strip()][-1:]
    rows.append({"mutation": name, "status": "KILLED" if proc.returncode != 0 else "SURVIVED", "tail": tail})
restore()
print(json.dumps(rows, ensure_ascii=False, indent=1))
