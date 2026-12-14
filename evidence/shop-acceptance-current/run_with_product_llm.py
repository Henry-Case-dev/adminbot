#!/usr/bin/env python3
"""Run one acceptance scenario with the product's own configured LLM.

The product configuration lives only in the authorized production env. It is
read read-only over SSH in memory and handed to the child process through
``SHOP_LLM_*`` env vars; the key is never printed, logged or written to
evidence. If the read fails, the scenario falls back to the harness provider
and the failure is recorded explicitly.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CRED = Path("/workspace/adminbot/deploy-credentials.txt")
REMOTE = r'''
import json
out={}
for p in ["/var/www/admin_bot/.env","/etc/adminbot.env","/var/www/admin_bot/.env.production"]:
    try:
        for line in open(p,encoding="utf-8",errors="replace"):
            line=line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k,v=line.split("=",1)
            k=k.strip(); v=v.strip().strip('"').strip("'")
            if k in ("LLM_API_KEY","LLM_BASE_URL","LLM_MODEL_NAME",
                     "LLM_FALLBACK_API_KEY","LLM_FALLBACK_BASE_URL",
                     "LLM_FALLBACK_MODEL") and k not in out:
                out[k]=v
    except FileNotFoundError:
        continue
print(json.dumps(out))
'''


def _value(line: str) -> str:
    return line.split(":", 1)[1].strip() if ":" in line \
        else line.split("=", 1)[1].strip()


def fetch_product_config() -> dict:
    lines = [line.strip() for line in CRED.read_text().splitlines()
             if line.strip()]
    host = lines[0].strip()
    user = _value(lines[1])
    password = _value(lines[-1] if len(lines) > 2 else lines[2])
    b64 = base64.b64encode(REMOTE.encode()).decode()
    cmd = [
        "sshpass", "-e", "ssh", "-o", "BatchMode=no",
        "-o", "ConnectTimeout=12", "-o", "StrictHostKeyChecking=accept-new",
        f"{user}@{host}",
        f"python3 -c \"import base64;exec(base64.b64decode('{b64}'))\"",
    ]
    env = dict(os.environ)
    env["SSHPASS"] = password
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True,
                          timeout=40)
    if proc.returncode != 0:
        raise RuntimeError("product LLM config read failed")
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    if not data.get("LLM_BASE_URL") or not data.get("LLM_API_KEY"):
        raise RuntimeError("product LLM config incomplete")
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--bootstrap-out", required=True)
    args = ap.parse_args()
    runner = Path(__file__).resolve().parent / "run_current.py"
    env = dict(os.environ)
    bootstrap = {"source": "production-env (read-only, not stored)"}
    try:
        data = fetch_product_config()
        env["SHOP_LLM_BASE_URL"] = data["LLM_BASE_URL"]
        env["SHOP_LLM_API_KEY"] = data["LLM_API_KEY"]
        env["SHOP_LLM_MODEL"] = data.get("LLM_MODEL_NAME") or "deepseek-v4-flash"
        host = re.sub(r"^https?://", "", data["LLM_BASE_URL"]).split("/")[0]
        bootstrap.update({"ok": True, "base_host": host,
                          "model": env["SHOP_LLM_MODEL"],
                          "key_len": len(data["LLM_API_KEY"])})
    except Exception as exc:   # noqa: BLE001 - honest fallback
        bootstrap.update({"ok": False, "error": type(exc).__name__})
    Path(args.bootstrap_out).write_text(
        json.dumps(bootstrap, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    cmd = [sys.executable, str(runner), "--scenario", args.scenario,
           "--out", args.out, "--work", args.work]
    proc = subprocess.run(cmd, env=env)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
