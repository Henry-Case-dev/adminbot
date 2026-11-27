"""Run the known base-red files in candidate and base trees (per-file, isolated)."""
import json
import re
import subprocess
import sys

PY = sys.executable
CAND = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b-fbaf7c20"
BASE = r"C:\Users\main\.config\opencode\WorkspaceData\runs\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b\probe-c7d6368302\base-10f389d74"
FILES = [
    "tests/test_outgoing_guard_round1022.py",
    "tests/test_tool_coordinator_round1026.py",
    "tests/test_unified_image_request_round1026.py",
    "tests/test_webapp_f9_round1025.py",
    "tests/test_prompt_field_audit.py",
    "tests/test_mod_acl_ux_01_m4_module_params.py",
    "tests/test_status_section_ui_merge_round1019.py",
    "tests/test_mca23_planned_vs_actual.py",
]


def run(root, file):
    proc = subprocess.run(
        [PY, "-m", "pytest", file, "-q", "-p", "no:cacheprovider"],
        cwd=root, capture_output=True, text=True, errors="replace",
        timeout=900)
    summary = ""
    failed = []
    for line in (proc.stdout or "").splitlines():
        if re.match(r"^\d+ (passed|failed)", line) or "failed," in line:
            summary = line.strip()
        if line.startswith("FAILED "):
            failed.append(line[len("FAILED "):].strip())
    return {"rc": proc.returncode, "summary": summary, "failed": failed}


out = {}
for file in FILES:
    out[file] = {"candidate": run(CAND, file), "base": run(BASE, file)}
    print(file, "| cand:", out[file]["candidate"]["summary"],
          "| base:", out[file]["base"]["summary"], flush=True)
with open(r"C:\Users\main\.config\opencode\WorkspaceData\runs\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b\probe-c7d6368302\base-red-compare.json",
          "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
