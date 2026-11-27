"""AST/inventory audit on the deployed 2.58.257 tree (read-only).

Reproduces the postdeploy-2 methodology for SD1-AC-21 / SD1-GRAL-01 and adds the
D6-19/D6-20 carriers. No imports of the product: pure `ast` parsing of files.
"""
import ast
import hashlib
import json
import pathlib
import re
import sys

TREE = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2])
DEPLOYED_SHA = "9516c912554bb1062f62a63b6689f418c1cb5425"

CARRIERS = [
    "services/source_reader.py",
    "services/diagnostic_collector.py",
    "services/evidence_bundle.py",
    "services/runtime_probes.py",
    "handlers/checkup.py",
    "services/self_diag_samples.py",
    "services/deploy_identity.py",
    "services/output_projection.py",
    "services/checkup_service.py",
]
FORBIDDEN_MODULES = {"subprocess", "pty", "shlex", "multiprocessing"}
FORBIDDEN_CALLS = {"system", "popen", "spawnl", "spawnv", "spawnve", "eval",
                   "exec", "compile", "__import__"}
REQUIRED_DENIED_KEYS = {
    "command", "shell", "sql", "query_sql", "path", "filename", "file", "url",
    "dsn", "token", "api_key", "chat_id", "telegram_id", "user_id", "host",
    "port", "root", "cmd", "env", "unit", "unit_override",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    report = {"deployed_sha": DEPLOYED_SHA, "tree": str(TREE), "modules": []}
    for rel in CARRIERS:
        path = TREE / rel
        src = path.read_text(encoding="utf-8")
        module = ast.parse(src, filename=rel)
        forbidden_imports = []
        forbidden_calls = []
        shell_true = []
        sqlite_connect = []
        for node in ast.walk(module):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_MODULES:
                        forbidden_imports.append(
                            {"line": node.lineno, "name": alias.name})
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root in FORBIDDEN_MODULES:
                    forbidden_imports.append(
                        {"line": node.lineno, "name": node.module})
            elif isinstance(node, ast.Call):
                func = node.func
                name = None
                if isinstance(func, ast.Attribute):
                    name = func.attr
                    base = func.value
                    if (isinstance(base, ast.Name)
                            and base.id == "sqlite3" and name == "connect"):
                        sqlite_connect.append({"line": node.lineno})
                    if (isinstance(base, ast.Name) and base.id == "os"
                            and name in {"system", "popen"}):
                        forbidden_calls.append(
                            {"line": node.lineno, "name": "os." + name})
                elif isinstance(func, ast.Name):
                    name = func.id
                    if name in {"eval", "exec", "compile", "__import__"}:
                        forbidden_calls.append(
                            {"line": node.lineno, "name": name})
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) \
                            and kw.value.value is True:
                        shell_true.append({"line": node.lineno})
        report["modules"].append({
            "path": rel, "bytes": path.stat().st_size, "sha256": sha256(path),
            "forbidden_imports": forbidden_imports,
            "shell_calls": forbidden_calls,
            "shell_true": shell_true,
            "sqlite3_connect": sqlite_connect,
        })

    # DENIED_ARGUMENT_KEYS literal in runtime_probes
    rp = TREE / "services/runtime_probes.py"
    tree = ast.parse(rp.read_text(encoding="utf-8"))
    denied = None
    for node in tree.body:
        targets = []
        value = None
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target,
                                                            ast.Name):
            targets = [node.target]
            value = node.value
        for target in targets:
            if target.id == "DENIED_ARGUMENT_KEYS" and value is not None:
                if (isinstance(value, ast.Call)
                        and isinstance(value.func, ast.Name)
                        and value.func.id in {"frozenset", "set"}
                        and value.args):
                    denied = ast.literal_eval(value.args[0])
                    denied_is_frozenset = value.func.id == "frozenset"
                else:
                    denied = ast.literal_eval(value)
                    denied_is_frozenset = False
    denied_list = sorted(denied) if denied else []
    report["denied_argument_keys"] = {
        "is_frozenset_literal": bool(
            locals().get("denied_is_frozenset")),
        "count": len(denied_list),
        "keys": denied_list,
        "missing_required": sorted(REQUIRED_DENIED_KEYS - set(denied_list)),
        "extra": sorted(set(denied_list) - REQUIRED_DENIED_KEYS),
    }

    # inventory across the whole deployed tree (python files only)
    files = [p for p in TREE.rglob("*.py")]
    product_dirs = ("services/", "web/", "handlers/", "tools/", "scripts/",
                    "config/")
    inventory = {
        "python_files": len(files),
        "python_files_product": 0,
        "diagnostic_collector_defs": [],
        "collect_for_checkup_defs": [],
        "collect_for_checkup_calls": [],
        "tool_router_class_defs": [],
        "telemetry_tables": [],
        "shell_true_all": [],
        "shell_true_product": [],
    }
    for path in files:
        rel = str(path.relative_to(TREE)).replace("\\", "/")
        if rel.startswith(("media/", ".git/")):
            continue
        is_product = rel.startswith(product_dirs)
        if is_product:
            inventory["python_files_product"] += 1
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        if re.search(r"^\s*class DiagnosticCollector\b", text, re.M):
            inventory["diagnostic_collector_defs"].append(rel)
        for m in re.finditer(r"^\s*(async )?def collect_for_checkup\b", text,
                             re.M):
            inventory["collect_for_checkup_defs"].append(
                "%s:%d" % (rel, text[:m.start()].count("\n") + 1))
        for m in re.finditer(r"collect_for_checkup\(", text):
            inventory["collect_for_checkup_calls"].append(
                "%s:%d" % (rel, text[:m.start()].count("\n") + 1))
        if re.search(r"^\s*class ToolRouter\b", text, re.M):
            inventory["tool_router_class_defs"].append(rel)
        if "shell=True" in text:
            inventory["shell_true_all"].append(rel)
            if is_product:
                inventory["shell_true_product"].append(rel)
        if re.search(r"CREATE TABLE[^;]*\b(gauge|metric|timeseries|"
                     r"samples_history)", text, re.I | re.S):
            inventory["telemetry_tables"].append(rel)
    report["inventory"] = inventory

    # D6-19/D6-20 analysis sources actually read by the endpoint
    routes = (TREE / "web/api/routes.py").read_text(encoding="utf-8")
    report["analytics_sources"] = {
        "endpoint": "/api/status/self-diagnosis",
        "blocks": [name for name in
                   ("incidents", "observed_vs_hypothesis", "golden_eval",
                    "code_checks", "db_growth", "queue_growth")
                   if '"%s":' % name in routes],
        "stores_read": sorted(set(re.findall(
            r"\b(mca_incidents|mca_events|self_diag_samples)\b", routes))),
        "golden_event_name": "self_diag_golden_run",
        "golden_written_by": "scripts/record_self_diag_golden.py",
    }
    samples = (TREE / "services/self_diag_samples.py").read_text(
        encoding="utf-8")
    maint = (TREE / "services/memory_maintenance.py").read_text(
        encoding="utf-8")
    report["samples_wiring"] = {
        "tick_seconds_constant": re.search(
            r"_SELF_DIAG_SAMPLE_TICK_SECONDS\s*=\s*(\d+)", maint).group(1),
        "job_id": re.search(r'JOB_SELF_DIAG_SAMPLES_ID\s*=\s*"([^"]+)"',
                            maint).group(1),
        "record_call": "self_diag_samples.record(self.db)" in maint,
        "prune_call": "self_diag_samples.prune(self.db)" in maint,
        "retention_days": re.search(
            r"SELF_DIAG_SAMPLE_RETENTION_DAYS\s*=\s*(\d+)", samples).group(1),
        "window_max_points": re.search(
            r"SELF_DIAG_SAMPLE_WINDOW_MAX_POINTS\s*=\s*(\d+)", samples).group(1),
        "table": "self_diag_samples",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("written", OUT)
    print("denied count", report["denied_argument_keys"]["count"],
          "missing", report["denied_argument_keys"]["missing_required"])
    print("collector defs", inventory["diagnostic_collector_defs"])
    print("tool router", inventory["tool_router_class_defs"])
    print("shell=True files", inventory["shell_true_all"])
    print("analytics blocks", report["analytics_sources"]["blocks"])


if __name__ == "__main__":
    main()
