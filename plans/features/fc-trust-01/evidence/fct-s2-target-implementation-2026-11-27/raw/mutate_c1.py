"""Corrective r1 harness for FCT-S2-TARGET (F1 + B1).

1. base-red: deployed-SHA sources + the corrected test file.
2. mutations M4, M5, X2 (descending anchors), X3 (extra anchors dropped),
   X4 (B1 attribution removed) on the fixed tree; each must fail its tests.

Writes .fct_evidence/{red_base_c1.txt,mutations_c1.json,mutations_c1.txt}.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = r"C:\Code\Python\adminbot\.venv\Scripts\python.exe"
BASE = "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c"
EVID = ROOT / ".fct_evidence"

SOURCE_FILES = [
    "handlers/factcheck.py",
    "services/factcheck_service.py",
    "services/factcheck_orchestrator.py",
]

TESTS = "tests/test_fc_trust_target.py"
T = "tests/test_fc_trust_target.py::"


def _read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(path, content):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)


def run(nodes, timeout=600):
    proc = subprocess.run(
        [PY, "-m", "pytest", *nodes, "-q", "-p", "no:cacheprovider", "-rf",
         "--no-header"],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    out = (proc.stdout or "") + (proc.stderr or "")
    failed = [line.split(" ")[1].split(" - ")[0]
              for line in out.splitlines()
              if line.startswith(("FAILED ", "ERROR "))]
    return proc.returncode, out, failed


def git(*args):
    subprocess.run(["git", *args], cwd=ROOT, check=True,
                   capture_output=True, text=True)


def base_red():
    git("checkout", BASE, "--", *SOURCE_FILES)
    try:
        code, out, failed = run([TESTS])
    finally:
        git("checkout", "HEAD", "--", *SOURCE_FILES)
    (EVID / "red_base_c1.txt").write_text(out, encoding="utf-8")
    passed = [line for line in out.splitlines() if "passed" in line]
    return {"returncode": code, "failed_node_ids": failed,
            "summary": passed[-1] if passed else "",
            "failed_count": len(failed)}


ANCHOR_RETURN = "        return tuple(sorted(anchors))\n"

MUTATIONS = [
    {
        "id": "M4",
        "row": "FCT-701",
        "what": "segment dedup removed",
        "file": "services/factcheck_service.py",
        "old": '        key = _norm_claim(value)\n',
        "new": '        key = f"{element_id}:{source}:{value}"\n',
        "nodes": [T + "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment"],
    },
    {
        "id": "M5",
        "row": "FCT-701",
        "what": "distinct theses merged into one segment",
        "file": "services/factcheck_service.py",
        "old": '        key = _norm_claim(value)\n',
        "new": '        key = _norm_claim(value)[:14]\n',
        "nodes": [T + "TestClaimSegments::test_distinct_theses_stay_separate"],
    },
    {
        "id": "X2",
        "row": "FCT-701",
        "what": "claim_anchor_ids in descending order",
        "file": "services/factcheck_service.py",
        "old": ANCHOR_RETURN,
        "new": "        return tuple(sorted(anchors, reverse=True))\n",
        "nodes": [T + "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment",
                  T + "TestClaimSegments::test_anchor_ids_descending_reply_matches_ascending_contract",
                  T + "TestClaimSegments::test_anchor_ids_ascending_for_distinct_theses_late_reply"],
    },
    {
        "id": "X3",
        "row": "FCT-701",
        "what": "extra member anchors dropped (one anchor per segment)",
        "file": "services/factcheck_service.py",
        "old": ANCHOR_RETURN,
        "new": "        return tuple(sorted(anchors)[:1])\n",
        "nodes": [T + "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment",
                  T + "TestClaimSegments::test_anchor_ids_descending_reply_matches_ascending_contract"],
    },
    {
        "id": "X4",
        "row": "FCT-701 (B1)",
        "what": "buffered caption attributed to the replied element",
        "file": "services/factcheck_service.py",
        "old": ("        if (buffered_caption is not None and str(base).strip() ==\n"
                "                buffered_caption and target_own_text != str(base).strip()):\n"),
        "new": "        if False:      # B1 attribution disabled (mutation)\n",
        "nodes": [T + "TestClaimSegments::test_buffered_caption_not_attributed_to_replied_element"],
    },
]


def main():
    EVID.mkdir(exist_ok=True)
    red = base_red()
    results = []
    lines = ["== RED at base %s (corrected test file, 30 tests) ==" % BASE,
             "failed=%d | %s" % (red["failed_count"], red["summary"])]
    lines += ["  " + node for node in red["failed_node_ids"]]
    for mutation in MUTATIONS:
        path = ROOT / mutation["file"]
        original = _read(path)
        if mutation["old"] not in original:
            results.append({"id": mutation["id"], "status": "NOT_APPLIED"})
            lines.append("%s: NOT_APPLIED" % mutation["id"])
            continue
        _write(path, original.replace(mutation["old"], mutation["new"], 1))
        try:
            code, out, failed = run(mutation["nodes"])
        finally:
            _write(path, original)
        killed = code != 0 and bool(failed)
        results.append({"id": mutation["id"], "row": mutation["row"],
                        "what": mutation["what"], "killed": killed,
                        "failed_node_ids": failed, "returncode": code})
        lines.append("%s %s -> %s | %s" % (
            mutation["id"], mutation["what"],
            "KILLED" if killed else "NOT KILLED", failed))
    (EVID / "mutations_c1.json").write_text(
        json.dumps({"base_red": red, "mutations": results}, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    (EVID / "mutations_c1.txt").write_text("\n".join(lines) + "\n",
                                           encoding="utf-8")
    print("\n".join(lines))
    git("status", "--porcelain")


if __name__ == "__main__":
    sys.exit(main())
