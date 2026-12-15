#!/usr/bin/env python3
"""Record exact candidate/worktree identity and UI file hashes."""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
REPO = HERE.parents[2]
CANDIDATE = "9c8c3b0cef549394ef7dd810a56a2fd282f51055"
BASE = "03cfcb3cd"
FILES = ["web/app.js", "web/index.html", "web/static/app.css",
         "web/api/routes.py", "services/dream_worker.py",
         "services/memory_diagnostics.py",
         "services/mca_dream_evidence.py"]


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=REPO,
                                   text=True).strip()


def show_bytes(rev: str, path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=REPO)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


base = git("rev-parse", BASE)
cand_tree = git("rev-parse", f"{CANDIDATE}^{{tree}}")
head = git("rev-parse", "HEAD")
head_tree = git("rev-parse", "HEAD^{tree}")
branch = git("rev-parse", "--abbrev-ref", "HEAD")
status = git("status", "--porcelain")
ancestor = subprocess.call(
    ["git", "merge-base", "--is-ancestor", CANDIDATE, "HEAD"], cwd=REPO) == 0
file_info = {}
for rel in FILES:
    wf = REPO / rel
    w = sha256_file(wf) if wf.exists() else None
    c = sha256_bytes(show_bytes(CANDIDATE, rel)) if rel.startswith("web/") \
        or rel.startswith("services/") else None
    file_info[rel] = {
        "worktree_sha256": w,
        "candidate_blob_sha256": c,
        "match_candidate": (w == c) if c is not None else None,
    }
app_diff = subprocess.check_output(
    ["git", "diff", BASE, CANDIDATE, "--", "web/app.js"], cwd=REPO, text=True)
(OUT / "raw").mkdir(parents=True, exist_ok=True)
(OUT / "raw" / "app-js-diff-base-candidate.patch").write_text(
    app_diff, encoding="utf-8")
template_css_diff = subprocess.check_output(
    ["git", "diff", BASE, CANDIDATE, "--", "web/index.html",
     "web/static/app.css"], cwd=REPO, text=True)
identity = {
    "task": "SYS-DREAM-BUDGETS-OFF-01 non-author visual re-verification",
    "date_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "worktree": str(REPO),
    "branch": branch,
    "head_commit": head,
    "head_tree": head_tree,
    "product_candidate": CANDIDATE,
    "product_candidate_tree": cand_tree,
    "base_commit": base,
    "candidate_is_ancestor_of_head": ancestor,
    "status_short": status.splitlines(),
    "ui_files": file_info,
    "web_index_css_diff_base_candidate_empty": template_css_diff == "",
    "app_js_diff_base_candidate": app_diff,
    "note": (
        "Exact product candidate web/* is served unmodified from the worktree; "
        "HEAD 4bd240276 only adds evidence/sys-dream-budgets-off-01/** on top "
        "of product candidate 9c8c3b0cef549394ef7dd810a56a2fd282f51055. "
        "This visual package adds evidence/sys-dream-budgets-off-visual/** only."
    ),
}
(OUT / "identity.json").write_text(
    json.dumps(identity, ensure_ascii=False, indent=2), encoding="utf-8")

lines = [
    "# Identity / binding for SYS-DREAM-BUDGETS-OFF visual evidence",
    f"date_utc: {identity['date_utc']}",
    f"worktree: {identity['worktree']}",
    f"branch: {branch}",
    f"HEAD commit: {head}",
    f"HEAD tree: {head_tree}",
    f"product candidate: {CANDIDATE}",
    f"product candidate tree: {cand_tree}",
    f"base commit: {base}",
    f"candidate_is_ancestor_of_head: {ancestor}",
    "status_short:",
    *[f"  {x}" for x in status.splitlines()],
    "ui files (worktree sha256 vs candidate git blob):",
]
for rel, info in file_info.items():
    lines.append(
        f"  {rel}: worktree={info['worktree_sha256']} "
        f"candidate_blob={info['candidate_blob_sha256']} "
        f"match={info['match_candidate']}")
lines.extend([
    f"web/index.html + web/static/app.css diff base..candidate empty: "
    f"{template_css_diff == ''}",
    "app.js changed hunks base..candidate:",
    app_diff,
    "scope: rendered local isolated stand only; no production auth/live "
    "Telegram/PG; API/PG/Telegram boundaries simulated.",
])
(OUT / "checks" / "identity.txt").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")
print("IDENTITY_OK", head, cand_tree)
