"""Narrow-symbol proof for services/factcheck_service.py (FCT-S2 corrective r1)."""
import ast
import difflib
import json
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
                    if isinstance(child, (ast.FunctionDef,
                                          ast.AsyncFunctionDef)):
                        out[f"{node.name}.{child.name}"] = (
                            child.lineno, child.end_lineno)
    return out


def owner(line, table):
    hits = [(name, span) for name, span in table.items()
            if span[0] <= line <= span[1]]
    if not hits:
        return None
    return sorted(hits, key=lambda item: item[1][1] - item[1][0])[0][0]


def main():
    new_text = (ROOT / "services/factcheck_service.py").read_text(
        encoding="utf-8")
    base_text = subprocess.run(
        ["git", "show", f"{BASE}:services/factcheck_service.py"],
        cwd=ROOT, capture_output=True, text=True).stdout
    new_spans, base_spans = spans(new_text), spans(base_text)
    added, removed = [], []
    matcher = difflib.SequenceMatcher(None, base_text.splitlines(),
                                      new_text.splitlines(), autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed.extend(range(i1 + 1, i2 + 1))
        if tag in ("replace", "insert"):
            added.extend(range(j1 + 1, j2 + 1))
    report = {"added_lines": len(added), "removed_lines": len(removed),
              "owners": {}, "outside_scope_lines": []}
    for line in added:
        name = owner(line, new_spans)
        report["owners"].setdefault(name, 0)
        report["owners"][name] += 1
        if (name or "").split(".")[0] not in ALLOWED:
            report["outside_scope_lines"].append(["added", line, name])
    for line in removed:
        name = owner(line, base_spans)
        if (name or "").split(".")[0] not in ALLOWED:
            report["outside_scope_lines"].append(["removed", line, name])
    report["forbidden_symbols_touched"] = sorted(
        name for name in report["owners"]
        if (name or "").split(".")[0] in FORBIDDEN)
    report["ok"] = not report["outside_scope_lines"] and \
        not report["forbidden_symbols_touched"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
