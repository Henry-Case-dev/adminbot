#!/usr/bin/env python3
"""Run the same probes against base archive and candidate; write evidence."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "08a7af46d6b45f15c4cd11cda49784a2917b62df"
PROBE = ROOT / "evidence/r06-personality-all-replies/scripts/baseline_probe.py"
PYTHON = sys.executable


def run_probe(root: Path) -> dict:
    out = subprocess.check_output(
        [PYTHON, str(PROBE), str(root)], cwd=str(root),
        stderr=subprocess.DEVNULL, text=True)
    return json.loads(out.strip().splitlines()[-1])


def extract_base(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output(
        ["git", "archive", BASE, "services", "config"], cwd=str(ROOT))
    import io, tarfile
    with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
        tf.extractall(dest)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="r06-base-", dir="/tmp/opencode"))
    try:
        extract_base(tmp)
        base_res = run_probe(tmp)
        cand_res = run_probe(ROOT)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    probes = {}
    for name in base_res:
        b = base_res[name].get("ok", False)
        c = cand_res.get(name, {}).get("ok", False)
        probes[name] = {
            "before_base": bool(b), "after_candidate": bool(c),
            "fixed": (not b) and bool(c),
            "before_detail": base_res[name],
            "after_detail": cand_res.get(name, {}),
        }
    payload = {
        "base": BASE,
        "probes": probes,
        "baseline_failures_fixed": sum(
            1 for p in probes.values() if p["fixed"]),
        "candidate_failures": sum(
            1 for p in probes.values() if not p["after_candidate"]),
    }
    out = ROOT / "plans/features/r06-personality/evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / "before-after.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# R06 rev2 · before/after baseline probes",
        "",
        f"Base: `{BASE}`; same synthetic history, controlled time/config.",
        "",
        "| Probe | Before (base) | After (candidate) | Fixed |",
        "|---|---|---|---|",
    ]
    for name, p in probes.items():
        lines.append(
            f"| `{name}` | {'PASS' if p['before_base'] else 'FAIL'} | "
            f"{'PASS' if p['after_candidate'] else 'FAIL'} | "
            f"{'yes' if p['fixed'] else 'no'} |")
    lines += ["", "```json",
              json.dumps(payload["probes"], ensure_ascii=False, indent=2),
              "```"]
    (out / "before-after.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "baseline_failures_fixed", "candidate_failures")},
        ensure_ascii=False))
    return 0 if payload["candidate_failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
