#!/usr/bin/env python3
"""Run every tests/js/*.js test in a root; record exit code and output tail."""
import argparse
import json
import pathlib
import subprocess
import time

ap = argparse.ArgumentParser()
ap.add_argument("root")
ap.add_argument("--out", required=True)
args = ap.parse_args()
root = pathlib.Path(args.root).resolve()
js_dir = root / "tests" / "js"
files = sorted(js_dir.glob("*.js"))
res = {}
for f in files:
    t = time.time()
    try:
        p = subprocess.run(["node", str(f)], cwd=str(root), capture_output=True,
                           text=True, timeout=25)
        code = p.returncode
        out = (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        code = 124
        out = "TIMEOUT"
    res[f.name] = {
        "code": code,
        "sec": round(time.time() - t, 2),
        "tail": out.strip().splitlines()[-4:] if out.strip() else [],
    }
    if code != 0:
        print("FAIL", f.name, res[f.name]["tail"][:2], flush=True)
ok = sum(1 for v in res.values() if v["code"] == 0)
fail = len(res) - ok
print(f"TOTAL {len(res)} OK {ok} FAIL {fail}")
pathlib.Path(args.out).write_text(json.dumps(
    {"root": str(root), "total": len(res), "ok": ok, "fail": fail, "tests": res},
    ensure_ascii=False, indent=2))
