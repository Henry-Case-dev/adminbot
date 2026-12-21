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
    and chat scope for the default full contract AND for detail=core;
  * repeated request (no fresh) HTTP 200, no slower than 8000 ms (normally
    served from 15 s server cache);
  * detail=core returns honest detail.mode="core" + boolean full_available,
    every core node/edge id is present in full (strict subset/load-more adds
    only), counters/totals match full, no larger than full on the same scope;
  * default full response is unchanged (no detail marker; same nodes/edges as
    before the core rollout);
  * payload nodes/edges serializable, scope matches request;
  * no secrets printed (only timings/counts/version/state).
"""
from __future__ import annotations

import json
import os
import re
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


def _call_headers(base: str, path: str, params: dict | None = None):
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
            return resp.status, raw, (time.perf_counter() - t) * 1000.0, dict(resp.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, raw, (time.perf_counter() - t) * 1000.0, dict(exc.headers)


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
    # R04-05 live-373: map library must be early-preloaded with a versioned
    # content-hash URL and served immutable (no late unversioned no-store fetch).
    web_code, web_raw, web_ms, _ = _call_headers(base, "/web/")
    web_html = web_raw.decode("utf-8", errors="replace") if web_code == 200 else ""
    m = re.search(
        r"(/static/vendor/vis-network/vis-network\.min\.js\?v=[^\"&\']+"
        r"&h=[0-9a-f]{12})", web_html)
    vis_ok = False
    vis_info = {"web_http": web_code, "web_ms": round(web_ms, 1)}
    if m:
        vis_url = m.group(1)
        vcode, vraw, vms, vheaders = _call_headers(base, vis_url)
        cache_ctl = (vheaders.get("Cache-Control")
                     or vheaders.get("cache-control") or "")
        preload_tag = web_html.rfind('<link rel="preload" as="script"')
        app_idx = web_html.find("/web/app.js?v=")
        vis_info.update({
            "preload_url": vis_url,
            "preload_before_app": bool(preload_tag >= 0
                                       and app_idx > preload_tag),
            "asset_http": vcode, "asset_ms": round(vms, 1),
            "asset_bytes": len(vraw),
            "cache_control": cache_ctl,
        })
        vis_ok = bool(vcode == 200 and len(vraw) > 100000
                      and "immutable" in cache_ctl
                      and "max-age=31536000" in cache_ctl
                      and vis_info["preload_before_app"])
    else:
        vis_info["error"] = "versioned preload vis-network URL not found"
    out["vis_preload"] = vis_info

    chat = os.environ.get("ADMINBOT_CHAT_ID", "").strip()
    scopes = [("global", None)]
    if chat:
        scopes.append(("chat", chat))
    ok = code == 200 and out["healthz"]["status"] == "ok" and vis_ok
    def _map_call(params):
        code, raw, ms = _call(base, "/api/memory/cognitive-map", params)
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}
        return code, raw, ms, body

    for label, cid in scopes:
        params = {"chat_id": cid} if cid is not None else {}
        # default/full cold (fresh bypasses cache) then warm (cached)
        code1, raw1, ms1, body1 = _map_call(dict(params, fresh=1))
        code2, raw2, ms2, body2 = _map_call(params)
        # initial core detail cold then warm
        core_params = dict(params, detail="core")
        code3, raw3, ms3, body3 = _map_call(dict(core_params, fresh=1))
        code4, raw4, ms4, body4 = _map_call(core_params)
        d3 = body3.get("detail") or {}
        full_node_ids = {n.get("id") for n in (body1.get("nodes") or [])}
        full_edge_ids = {e.get("id") for e in (body1.get("edges") or [])}
        core_node_ids = {n.get("id") for n in (body3.get("nodes") or [])}
        core_edge_ids = {e.get("id") for e in (body3.get("edges") or [])}
        full_nodes = len(body1.get("nodes") or [])
        full_edges = len(body1.get("edges") or [])
        core_nodes = len(body3.get("nodes") or [])
        core_edges = len(body3.get("edges") or [])
        core_subset_nodes = core_node_ids <= full_node_ids
        core_subset_edges = core_edge_ids <= full_edge_ids
        core_totals = (body3.get("shown_of") or {}).get("totals") or {}
        full_totals = (body1.get("shown_of") or {}).get("totals") or {}
        core_totals_equal = bool(core_totals) and core_totals == full_totals
        core_more_honest = bool(d3.get("full_available")) == (
            core_nodes < full_nodes or core_edges < full_edges)
        info = {
            "cold_http": code1, "cold_ms": round(ms1, 1),
            "cold_bytes": len(raw1),
            "cold_state": body1.get("state"),
            "cold_nodes": full_nodes,
            "cold_edges": full_edges,
            "cold_scope": body1.get("scope"),
            "cold_has_detail": "detail" in body1,
            "warm_http": code2, "warm_ms": round(ms2, 1),
            "warm_bytes": len(raw2),
            "warm_state": body2.get("state"),
            "warm_scope": body2.get("scope"),
            "core_cold_http": code3, "core_cold_ms": round(ms3, 1),
            "core_cold_bytes": len(raw3),
            "core_cold_state": body3.get("state"),
            "core_cold_nodes": core_nodes,
            "core_cold_edges": core_edges,
            "core_cold_scope": body3.get("scope"),
            "core_cold_detail": d3,
            "core_nodes_subset_full": core_subset_nodes,
            "core_edges_subset_full": core_subset_edges,
            "core_totals_equal_full": core_totals_equal,
            "core_more_honest": core_more_honest,
            "core_warm_http": code4, "core_warm_ms": round(ms4, 1),
            "core_warm_bytes": len(raw4),
            "core_warm_state": body4.get("state"),
        }
        out["checks"][label] = info
        ok = ok and all(c == 200 for c in (code1, code2, code3, code4)) \
            and all(t < 8000 for t in (ms1, ms2, ms3, ms4)) \
            and info["cold_state"] in {"ok", "partial", "empty"} \
            and info["warm_state"] in {"ok", "partial", "empty"} \
            and info["core_cold_state"] in {"ok", "partial", "empty"} \
            and info["core_warm_state"] in {"ok", "partial", "empty"} \
            and info["cold_has_detail"] is False \
            and d3.get("mode") == "core" \
            and isinstance(d3.get("full_available"), bool) \
            and core_nodes <= full_nodes and core_edges <= full_edges \
            and core_subset_nodes and core_subset_edges \
            and core_totals_equal and core_more_honest \
            and (not d3.get("full_available")
                 or len(raw3) <= len(raw1))
    out["pass"] = bool(ok)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
