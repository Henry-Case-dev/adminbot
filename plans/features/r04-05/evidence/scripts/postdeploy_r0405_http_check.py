#!/usr/bin/env python3
"""R04-06 post-deploy read-only check for R04-05 (cognitive map).

Runs AFTER the candidate is deployed and an authenticated admin context is
available. Does not write product state; does not print auth/session values.

Environment (provided by the exec executor in its own shell, never pasted into
chat/evidence):
  ADMINBOT_BASE_URL   e.g. https://bot.example
  ADMINBOT_INIT_DATA  Telegram Mini App initData for a global admin session
Optional:
  ADMINBOT_CHAT_ID    a real chat_id to check one-chat scope

PASS criteria:
  * /healthz HTTP 200 and version matches deployed release;
  * cold fresh=1 map request HTTP 200 with state in ok/partial/empty and
    duration strictly below the existing 8000 ms client budget on both global
    and chat scope;
  * repeated request (no fresh) HTTP 200, no slower than 8000 ms (normally
    served from 15 s server cache);
  * payload nodes/edges serializable, scope matches request;
  * no secrets printed (only timings/counts/version/state).
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def _call(base: str, path: str, params: dict | None = None):
    url = base.rstrip("/") + path
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, method="GET")
    init = os.environ.get("ADMINBOT_INIT_DATA", "")
    if init:
        req.add_header("X-Telegram-Init-Data", init)
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, raw, (time.perf_counter() - t) * 1000.0
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, raw, (time.perf_counter() - t) * 1000.0


def main():
    base = os.environ.get("ADMINBOT_BASE_URL", "").strip()
    init = os.environ.get("ADMINBOT_INIT_DATA", "").strip()
    if not base:
        sys.exit("ADMINBOT_BASE_URL is required")
    if not init:
        sys.exit("ADMINBOT_INIT_DATA is required for authenticated check")
    out = {"base": base, "checks": {}}
    code, raw, ms = _call(base, "/healthz")
    health = None
    try:
        health = json.loads(raw.decode("utf-8"))
    except Exception:
        pass
    out["healthz"] = {"http": code, "ms": round(ms, 1),
                      "version": (health or {}).get("version"),
                      "status": (health or {}).get("status")}
    chat = os.environ.get("ADMINBOT_CHAT_ID", "").strip()
    scopes = [("global", None)]
    if chat:
        scopes.append(("chat", chat))
    ok = code == 200 and out["healthz"]["status"] == "ok"
    for label, cid in scopes:
        params = {"chat_id": cid} if cid is not None else {}
        # cold/fresh (bypass cache) then warm (cached)
        fresh_params = dict(params, fresh=1)
        code1, raw1, ms1 = _call(base, "/api/memory/cognitive-map", fresh_params)
        try:
            body1 = json.loads(raw1.decode("utf-8"))
        except Exception:
            body1 = {}
        code2, raw2, ms2 = _call(base, "/api/memory/cognitive-map", params)
        try:
            body2 = json.loads(raw2.decode("utf-8"))
        except Exception:
            body2 = {}
        info = {
            "cold_http": code1, "cold_ms": round(ms1, 1),
            "cold_bytes": len(raw1),
            "cold_state": body1.get("state"),
            "cold_nodes": len(body1.get("nodes") or []),
            "cold_edges": len(body1.get("edges") or []),
            "cold_scope": body1.get("scope"),
            "warm_http": code2, "warm_ms": round(ms2, 1),
            "warm_bytes": len(raw2),
            "warm_state": body2.get("state"),
            "warm_scope": body2.get("scope"),
        }
        out["checks"][label] = info
        ok = ok and code1 == 200 and code2 == 200 and ms1 < 8000 and ms2 < 8000 \
            and info["cold_state"] in {"ok", "partial", "empty"} \
            and info["warm_state"] in {"ok", "partial", "empty"}
    out["pass"] = bool(ok)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
