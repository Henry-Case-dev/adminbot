"""Narrow-symbol proof for services/factcheck_service.py (FCT-S2 write scope)."""
import ast
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c"
ALLOWED = {"ClaimPublication", "ClaimMediaMaterial",
           "resolve_claim_publication", "load_claim_media",
           "trace_fields", "emit_target_trace"}
FORBIDDEN = {"_check_claim_pipeline", "FactCheckService"}


def spans(text):
    tree = ast.parse(text)
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef,
                            ast.AsyncFunctionDef)):
            out[node.name] = (node.lineno, node.end_lineno)
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        out[f"{node.name}.{child.name}"] = (
                            child.lineno, child.end_lineno)
    return out


def changed_lines(base_text, new_text):
    base_lines = base_text.splitlines()
    new_lines = new_text.splitlines()
    proc = subprocess.run(
        ["git", "diff", "-U0", BASE, "--", "services/factcheck_service.py"],
        cwd=ROOT, capture_output=True, text=True)
    added, removed = [], []
    for line in proc.stdout.splitlines():
        match = re.match(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if not match:
            continue
        start_old = int(match.group(1))
        # -U0: the hunk header alone does not give the count reliably when a
        # section is a pure insertion; fall back to the following lines.
    # Deterministic fallback: diff the line lists ourselves.
    import difflib
    sm = difflib.SequenceMatcher(None, base_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "delete"):
            removed.extend(range(i1 + 1, i2 + 1))
        if tag in ("replace", "insert"):
            added.extend(range(j1 + 1, j2 + 1))
    return sorted(set(added)), sorted(set(removed))


def owner(line, table):
    hits = [(name, span) for name, span in table.items()
            if span[0] <= line <= span[1]]
    if not hits:
        return None
    # innermost (method) wins
    return sorted(hits, key=lambda item: item[1][1] - item[1][0])[0][0]


def main():
    new_text = (ROOT / "services/factcheck_service.py").read_text(
        encoding="utf-8")
    base_text = subprocess.run(
        ["git", "show", f"{BASE}:services/factcheck_service.py"],
        cwd=ROOT, capture_output=True, text=True).stdout
    new_spans, base_spans = spans(new_text), spans(base_text)
    added, removed = changed_lines(base_text, new_text)
    report = {"added_lines": len(added), "removed_lines": len(removed),
              "allowed_symbols": sorted(ALLOWED), "owners": {}}
    outside = []
    for line in added:
        name = owner(line, new_spans)
        report["owners"].setdefault(name, 0)
        report["owners"][name] += 1
        top = (name or "").split(".")[0]
        if top not in ALLOWED:
            outside.append(("added", line, name))
    for line in removed:
        name = owner(line, base_spans)
        top = (name or "").split(".")[0]
        if top not in ALLOWED:
            outside.append(("removed", line, name))
    forbidden_touched = sorted(
        name for name in report["owners"]
        if (name or "").split(".")[0] in FORBIDDEN)
    report["outside_scope_lines"] = outside
    report["forbidden_symbols_touched"] = forbidden_touched
    report["ok"] = not outside and not forbidden_touched
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
