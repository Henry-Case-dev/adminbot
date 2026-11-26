import glob
import json

for p in sorted(glob.glob("shots-*/m4a-e2e-report.json")):
    j = json.load(open(p, encoding="utf-8"))
    fl = j.get("failures") or []
    print("==", p, "n=", len(fl))
    for f in fl:
        print("   -", f)
    for key in ("w2b_b2_experience_one_fetch", "w2b_b3_random_overview",
                "w2b_b2_experience_overview", "w2b_b3_summary_one_fetch",
                "w2b_b3_summary_overview", "w2b_b2_factcheck_one_fetch"):
        v = (j.get("flows") or {}).get(key)
        if v is not None:
            slim = {k: v[k] for k in ("before", "after", "idle", "chipsRows",
                                      "dupChips", "ovRows", "ovBlocks",
                                      "ovCount", "tab")
                    if k in v}
            print("     ", key, slim)
