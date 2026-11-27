"""Focused follow-up on the two audit ambiguities (AST-level, read-only)."""
import ast
import json
import pathlib
import re
import sys

TREE = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2])

report = {}

# 1) true AST-level definitions of collect_for_checkup + call sites
defs, calls = [], []
for path in TREE.rglob("*.py"):
    rel = str(path.relative_to(TREE)).replace("\\", "/")
    if not rel.startswith(("services/", "web/", "handlers/", "tools/",
                           "scripts/", "tests/")):
        continue
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    except Exception:
        continue
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                node.name == "collect_for_checkup":
            defs.append("%s:%d" % (rel, node.lineno))
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(
                f, "id", None)
            if name == "collect_for_checkup":
                calls.append("%s:%d" % (rel, node.lineno))
report["collect_for_checkup_defs_ast"] = defs
report["collect_for_checkup_calls_ast"] = calls
report["collect_for_checkup_calls_product"] = [
    c for c in calls if not c.startswith("tests/")]

# 2) authorised subprocess use in deploy_identity: which executables
deploy = TREE / "services/deploy_identity.py"
src = deploy.read_text(encoding="utf-8")
tree = ast.parse(src)
cmd_arrays = []
for node in ast.walk(tree):
    if isinstance(node, ast.Call):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
        if name in {"run", "check_output", "Popen", "call"}:
            first = None
            if node.args:
                arg = node.args[0]
                try:
                    first = ast.literal_eval(arg)
                except Exception:
                    first = ast.dump(arg)[:80]
            cmd_arrays.append({"line": node.lineno, "argv0": first})
git_only = []
for entry in cmd_arrays:
    argv0 = entry["argv0"]
    if isinstance(argv0, (list, tuple)) and argv0:
        git_only.append({"line": entry["line"], "program": argv0[0]})
report["deploy_identity_subprocess"] = {
    "call_sites": cmd_arrays,
    "programs": sorted({g["program"] for g in git_only}),
    "git_only": all(g["program"].endswith("git") for g in git_only),
    "shell_true": "shell=True" in src,
}

# 3) which files declare telemetry-ish tables
tables = []
for path in TREE.rglob("*.py"):
    rel = str(path.relative_to(TREE)).replace("\\", "/")
    if not rel.startswith(("services/", "web/", "handlers/")):
        continue
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)", text):
        tables.append({"path": rel, "table": m.group(1)})
report["create_tables_product"] = tables

# 4) D6 endpoints: analytics blocks and their stores in code
routes = (TREE / "web/api/routes.py").read_text(encoding="utf-8")
report["golden_event"] = {
    "written": "scripts/record_self_diag_golden.py",
    "writer_mentions_event": "self_diag_golden_run" in
    (TREE / "scripts/record_self_diag_golden.py").read_text(encoding="utf-8"),
    "read_in_routes": "self_diag_golden_run" in routes,
}
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1),
               encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1)[:2500])
