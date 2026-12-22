#!/usr/bin/env python3
"""Independent rendered QRNG fixture for integrated candidate (loopback only).

Serves real candidate web/ files with existing admin-ui fixture stand data,
plus controlled QRNG config/status scenario payloads and config POST endpoint
mirroring the server-confirmed chain contract. Used only for reviewer browser
probes; no production/Telegram/IBM network. Server-side Q1-Q11 semantics are
independently exercised in candidate_qrng_server.py and candidate tests.
"""
from __future__ import annotations
import argparse
import copy
import datetime
import importlib.util
import json
import pathlib
import re
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT_DEFAULT = HERE.parents[1]
FIXTURE_REL = "plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py"
FIXED_TS = 1767225600.0  # synthetic clock for stable dates

QRNG_KEYS = [
    "random.primary_provider", "random.fallback_order", "random.fallback_enabled",
    "memory.random_source", "memory.random_fallback_to_pseudorandom",
    "keys.random_ibm_api_key", "keys.random_ibm_crn",
]


def qrng_item(key, value, source="default", **extra):
    row = {
        "key": key, "category": "random" if key.startswith("random.") else (
            "limits" if key.startswith("memory.") else "keys"),
        "group": "random_source" if key.startswith("random.") else (
            "limits_memory" if key.startswith("memory.") else "keys_random"),
        "title": key, "description": "QRNG fixture setting",
        "type": "str", "value": value, "widget": "", "stage": None,
        "per_chat": False, "can_edit": True, "source": source,
    }
    if key.startswith("keys."):
        row.update({"secret": True, "configured": bool(value)})
    row.update(extra)
    return row


def scenario_default(scenario="Q1_auto"):
    st = {
        "scenario": scenario,
        "config": {
            "random.primary_provider": ("", "default"),
            "random.fallback_order": ([], "global"),
            "random.fallback_enabled": (True, "default"),
            "memory.random_source": ("quantum", "global"),
            "memory.random_fallback_to_pseudorandom": (True, "global"),
            "keys.random_ibm_api_key": (None, "global"),
            "keys.random_ibm_crn": (None, "global"),
        },
        "providers": {
            "ibm_quantum": {"reserve": 0, "quarantined": 0, "configured": True,
                            "state": "degraded", "key_present": True,
                            "crn_present": True, "key_present_flag": True,
                            "last_refill_at": 1767000000, "last_refill_length": 1024},
            "anu": {"reserve": 2, "quarantined": 0, "configured": True,
                    "state": "active", "last_refill_at": 1767100000,
                    "last_refill_length": 1024},
            "lfdr": {"reserve": 3, "quarantined": 0, "configured": True,
                     "state": "active", "last_refill_at": 1767200000,
                     "last_refill_length": 1024},
        },
        "buffer_max": 2048, "low_watermark": 256,
        "last_use": {"draw_id": "fixture-q1-draw", "created_at": 1767225000,
                     "source": "quantum", "provider": "anu", "provider_id": "anu",
                     "fallback_reason": "reserve_empty", "purpose": "random_uses_memory",
                     "selected_id": "alt-2"},
        "last_batch": {"batch_id": "b-anu-1", "provider": "anu", "provider_id": "anu",
                       "created_at": 1767100000, "length": 1024, "config_matches": True},
        "draws": {"quantum": 2, "pseudorandom": 0},
        "ibm_diagnosis": {
            "classification": "resource", "healthy": False,
            "config_matches": True,
            "last_refill": {"ts": 1767000000, "stage": "instance", "code": "permission_denied",
                            "http_status": None, "sdk_code": "403",
                            "exception_type": "IbmError", "config_matches": True,
                            "retry_state": "blocked_until_config_change",
                            "cached_response": False, "length": None},
            "last_access": None,
        },
        "quantum": None,
        "fault": {"fail_next_save": False},
        "requests": [],
    }
    return st


def q11_quantum(mode="scheduled"):
    # service-shaped qnd block for two mechanisms
    now = int(time.time())
    future = now + 3600
    past = now - 86400
    mech = {}
    for mid in ("nostalgia", "initiative"):
        m = {
            "chats": 1, "draws_quantum": 2, "draws_pseudorandom": 0,
            "last_check_ts": now - 600,
            "last_draw": {"ts": now - 300, "source": "quantum", "provider": "anu"},
            "honesty": {"status_word_allowed": True, "headline": "квантовый источник"},
            "publications": {"published": 1, "silent": 0, "deferred": 0,
                             "deliveries": 1, "silence_by_cause": {}},
            "evaluations": {"schedule": 3, "event": 0},
            "candidates": [], "interval_histogram": [],
        }
        if mode == "scheduled":
            m.update({"next_due_state": "scheduled", "next_due_ts": future,
                      "next_due_in_seconds": future - now, "next_due_raw_ts": None,
                      "next_due_overdue_seconds": None})
        elif mid == "nostalgia":
            # legacy past date after future last check (bug scenario from addendum §1)
            m.update({"next_due_state": "overdue", "next_due_ts": None,
                      "next_due_raw_ts": past, "next_due_in_seconds": None,
                      "next_due_overdue_seconds": now - past})
        elif mid == "initiative":
            m.update({"next_due_state": "disabled", "next_due_ts": None,
                      "next_due_raw_ts": None, "next_due_in_seconds": None,
                      "next_due_overdue_seconds": None})
        mech[mid] = m
    return {"enabled": True, "mechanisms": mech, "hours": 24,
            "generated_at": now}


def recompute_random(scn):
    cfg = {k: v[0] for k, v in scn["config"].items()}
    providers = scn["providers"]
    factory = ["ibm_quantum", "anu", "lfdr"]
    auto_tail = ["anu", "lfdr"]  # DEFAULT_FALLBACK_ORDER
    primary_raw = cfg.get("random.primary_provider") or ""
    primary = primary_raw if primary_raw in factory else "ibm_quantum"
    primary_state = "set" if primary_raw in factory else "absent"
    fb_on = bool(cfg.get("random.fallback_enabled", True))
    raw_order = cfg.get("random.fallback_order")
    if raw_order is None:
        order_state = "absent"; saved = []
    elif isinstance(raw_order, list):
        cleaned = []
        for x in raw_order:
            if x in factory and x != primary and x not in cleaned:
                cleaned.append(x)
        if len(cleaned) != len(raw_order) or any(
                not isinstance(x, str) or x not in factory or x == primary for x in raw_order):
            order_state = "requires_resolution"
        else:
            order_state = "set"
        saved = cleaned
    else:
        order_state = "requires_resolution"; saved = []
    local_mode = str(cfg.get("memory.random_source", "quantum")) == "pseudorandom"
    prng_allowed = bool(cfg.get("memory.random_fallback_to_pseudorandom", True))
    if not fb_on:
        order_mode = "primary_only"; effective = [primary]
    elif order_state == "requires_resolution":
        order_mode = "invalid_normalized"; effective = [primary]
    elif order_state == "absent" or (isinstance(raw_order, list) and not saved):
        order_mode = "automatic"
        effective = [primary] + [x for x in auto_tail if x != primary]
        effective = list(dict.fromkeys(effective))
    else:
        order_mode = "manual"; effective = [primary] + [x for x in saved if x != primary]
    reserve = {pid: int(providers.get(pid, {}).get("reserve", 0) or 0) for pid in factory}
    total = sum(reserve.values())
    reachable = sum(reserve.get(pid, 0) for pid in effective)
    if local_mode:
        selected_source = "pseudorandom"; effective_source = "pseudorandom"
        effective_provider = None; quantum_active = False; blocker = None
        prng_active = False
    else:
        selected_source = "quantum"
        effective_provider = next((pid for pid in effective if reserve.get(pid, 0) > 0), None)
        if effective_provider:
            effective_source = "quantum"; quantum_active = True; blocker = None; prng_active = False
        elif prng_allowed:
            effective_source = "pseudorandom"; quantum_active = False
            blocker = "reserve_empty"; prng_active = True
        else:
            effective_source = "deferred"; quantum_active = False
            blocker = "reserve_empty"; prng_active = False
    skip = []
    for pid in effective:
        if pid == effective_provider:
            break
        if reserve.get(pid, 0) <= 0:
            skip.append({"provider": pid, "reason": "reserve_empty"})
    prov_list = []
    titles = {"ibm_quantum": "IBM Quantum", "anu": "ANU Quantum Numbers", "lfdr": "LfDR QRNG"}
    for pid in factory:
        p = providers.get(pid, {})
        entry = {
            "id": pid, "title": titles[pid], "entropy_class": "hardware" if pid != "lfdr" else "hardware",
            "requires_key": pid != "lfdr", "configured": bool(p.get("configured", True)),
            "reserve": reserve[pid], "consumable": reserve[pid] > 0,
            "quarantined": int(p.get("quarantined", 0) or 0),
            "config_matches": True,
            "state": p.get("state", "active" if reserve[pid] > 0 else "unconfigured"),
            "last_refill_at": p.get("last_refill_at"),
            "last_refill_length": p.get("last_refill_length"),
            "last_check": None, "last_check_at": None, "last_check_healthy": None,
            "key_present": bool(p.get("key_present", pid == "ibm_quantum")),
            "crn_present": bool(p.get("crn_present", pid == "ibm_quantum")),
        }
        if pid == "ibm_quantum":
            diag = copy.deepcopy(scn.get("ibm_diagnosis") or {})
            entry["diagnosis"] = diag
            entry["last_error"] = "permission_denied" if diag.get("classification") else None
            entry["last_stage"] = "permission"
            entry["last_failure_at"] = 1767000000
        prov_list.append(entry)
    ibm_diag = copy.deepcopy(scn.get("ibm_diagnosis") or {})
    if ibm_diag:
        ibm_diag["events"] = {"last_refill": ibm_diag.get("last_refill"),
                              "last_access": ibm_diag.get("last_access")}
    forecast = {
        "mode": effective_source if effective_source != "deferred" else "deferred",
        "selected_source": selected_source, "primary_provider": primary,
        "primary_setting_state": primary_state, "resolved_primary": primary,
        "effective_provider": effective_provider, "order": effective,
        "order_mode": order_mode, "fallback_enabled": fb_on,
        "fallback_order_raw": raw_order, "fallback_order_state": order_state,
        "reserve_total": total, "reserve_reachable": reachable,
        "skipped": skip, "blocker": blocker,
        "fallback_provider": skip[0]["provider"] if skip else None,
        "local_fallback_allowed": prng_allowed, "computed_without_request": True,
    }
    last_use = copy.deepcopy(scn.get("last_use"))
    if last_use:
        last_use["provider_id"] = last_use.get("provider_id") or (
            "anu" if last_use.get("provider") == "anu" else last_use.get("provider"))
    last_batch = copy.deepcopy(scn.get("last_batch"))
    return {
        "enabled": True, "available": True,
        "selected_source": selected_source, "effective_source": effective_source,
        "quantum_active": quantum_active,
        "effective_provider": effective_provider, "provider": effective_provider,
        "primary_provider": primary, "primary_setting_raw": primary_raw,
        "primary_setting_state": primary_state, "resolved_primary": primary,
        "fallback_enabled": fb_on, "fallback_order": saved,
        "fallback_order_raw": raw_order, "fallback_order_state": order_state,
        "fallback_order_mode": order_mode, "effective_order": effective,
        "blocker": blocker, "fallback_reason": blocker,
        "fallback_provider": skip[0]["provider"] if skip else None,
        "skip_reasons": skip, "forecast": forecast,
        "providers": prov_list,
        "provider_reserve": reserve,
        "provider_quarantined": {pid: int(providers.get(pid, {}).get("quarantined", 0) or 0) for pid in factory},
        "reserve_total": total, "reserve_reachable": reachable,
        "reserve_remaining": total, "buffer_max": scn.get("buffer_max", 2048),
        "low_watermark": scn.get("low_watermark", 256),
        "last_use": last_use, "last_batch": last_batch,
        "last_event_at": (last_use or {}).get("created_at"),
        "last_event_kind": "use" if last_use else None,
        "draws": copy.deepcopy(scn.get("draws") or {"quantum": 0, "pseudorandom": 0}),
        "last_fallback_reason": None, "last_fallback_at": None,
        "ibm_diagnosis": ibm_diag,
        "prng_active": prng_active, "prng_setting": prng_allowed,
        "fallback_setting": prng_allowed,
        "entropy_class": "hardware" if quantum_active else None,
        "recent_draws": [], "recent_draws_scope": "global",
        "key_present": bool((scn["providers"].get("anu") or {}).get("reserve", 0) > 0 or True),
        "available": True, "plan": "Open",
        "field": {"ready": False, "state": "deferred", "deferred": True, "window_days": 30},
        "uses": {"enabled": None, "deferred": True, "events": [], "cursor": None, "scope": "global"},
    }


def load_fixture(root):
    spec = importlib.util.spec_from_file_location("r05b_qrng_fixture_base", root / FIXTURE_REL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8891)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    mod = load_fixture(root)
    mod.ROOT = root; mod.WEB = root / "web"; mod.STATIC = mod.WEB / "static"
    mod.VERSION = "2.58.376"
    mod.time.time = lambda: FIXED_TS
    mod.iso = lambda ts=None: datetime.datetime.fromtimestamp(
        FIXED_TS if ts is None else ts, datetime.timezone.utc).isoformat()

    SCEN = {"active": scenario_default(), "seq": 0}

    orig_base_items = mod.base_config_items
    def base_items_ext():
        items = orig_base_items()
        items = [it for it in items if it["key"] not in QRNG_KEYS]
        scn = SCEN["active"]
        for key in QRNG_KEYS:
            val, source = scn["config"].get(key, (None, "default"))
            items.append(qrng_item(key, val, source))
        return items
    mod.base_config_items = base_items_ext

    orig_status = mod.status_payload
    def status_ext(query, headers):
        p = orig_status(query, headers)
        scn = SCEN["active"]
        p["random"] = recompute_random(scn)
        if scn.get("quantum") is not None:
            p["quantum"] = copy.deepcopy(scn["quantum"])
        else:
            p["quantum"] = {"enabled": False, "reason": "disabled", "mechanisms": {}}
        return p
    mod.status_payload = status_ext

    orig_api_get = mod.api_get
    def api_get_ext(path, query, headers):
        if path == "/api/status/summary":
            code, payload = orig_api_get(path, query, headers)
            if code == 200 and isinstance(payload, dict):
                full = mod.status_payload(query, headers)
                payload["random"] = full.get("random")
                payload["quantum"] = full.get("quantum")
                payload["experience"] = full.get("experience")
                payload["intents"] = full.get("intents")
            return code, payload
        if path == "/api/config":
            # current_config_payload uses STATE base_items built at reset; rebuild
            # values from active scenario so POST updates are reflected.
            code, payload = orig_api_get(path, query, headers)
            if code == 200 and isinstance(payload, dict):
                scn = SCEN["active"]
                for it in payload.get("items", []):
                    if it.get("key") in scn["config"]:
                        val, src = scn["config"][it["key"]]
                        it["value"] = val; it["source"] = src
                        it["global_value"] = val
                payload["modules"] = copy.deepcopy(mod.MODULES)
            return code, payload
        return orig_api_get(path, query, headers)
    mod.api_get = api_get_ext

    orig_api_post = mod.api_post
    def api_post_ext(path, query, headers, body, raw_len):
        if path == "/api/random/test" and isinstance(body, dict):
            mod.record_request("POST", path, headers, body)
            scn = SCEN["active"]
            prov = str(body.get("provider") or "")
            if prov == "ibm_quantum":
                now = int(time.time())
                scn["ibm_diagnosis"] = {
                    "classification": None, "healthy": True,
                    "config_matches": True,
                    "last_refill": (scn.get("ibm_diagnosis") or {}).get("last_refill"),
                    "last_access": {"ts": now, "healthy": True, "stage": "instance",
                                    "blocker": None, "http_status": None,
                                    "sdk_code": None, "exception_type": None,
                                    "config_matches": True, "retry_state": None,
                                    "cached_response": False},
                }
                scn["providers"]["ibm_quantum"]["state"] = "checked"
                return 200, {"ok": True, "provider": "ibm_quantum", "healthy": True,
                             "persisted": True, "config_matches": True,
                             "deposited": False, "checked_at": now}
            return 200, {"ok": True, "provider": prov, "healthy": True,
                         "persisted": True, "config_matches": True,
                         "deposited": False}
        if path == "/api/config" and isinstance(body, dict):
            mod.record_request("POST", path, headers, body)
            scn = SCEN["active"]
            items = body.get("items") or []
            keys = [str(it.get("key")) for it in items if isinstance(it, dict) and it.get("key")]
            scn["requests"].append({"keys": keys, "body": copy.deepcopy(body), "ts": mod.iso()})
            if scn["fault"].get("fail_next_save"):
                scn["fault"]["fail_next_save"] = False
                return 500, {"detail": "fixture save failure"}
            for it in items:
                if not isinstance(it, dict) or not it.get("key"):
                    continue
                key = str(it["key"]); keys.append(key)
                if key not in scn["config"]:
                    # unrelated key preserve in STATE as before
                    mod.STATE["global_values"][key] = it.get("value")
                    continue
                if it.get("mode") == "inherit":
                    default_vals = {
                        "random.primary_provider": "", "random.fallback_order": None,
                        "random.fallback_enabled": True, "memory.random_source": "quantum",
                        "memory.random_fallback_to_pseudorandom": True,
                    }
                    if key not in default_vals:
                        return 422, {"detail": "inherit not allowed"}
                    scn["config"][key] = [default_vals[key], "default"]
                else:
                    val = it.get("value")
                    # server-side contract guard: primary must not be in manual fallback order
                    if key == "random.primary_provider" and val in (
                            (scn["config"].get("random.fallback_order") or [None])[0] or []):
                        return 422, {"detail": "primary in fallback_order"}
                    scn["config"][key] = [val, "global"]
            now = mod.iso()
            mod.STATE["global_values"].update({k: scn["config"][k][0] for k in keys if k in scn["config"]})
            mod.STATE["updated_at"]["global"] = now
            mod.STATE["revision"]["global"] = "rev-qrng-" + str(int(time.time() * 1000))
            return 200, {"updated": keys, "saved": keys, "updated_at": now,
                         "revalidated": True}
        return orig_api_post(path, query, headers, body, raw_len)
    mod.api_post = api_post_ext

    # Override do_GET/do_POST for /__test/rng_* endpoints
    OrigHandler = mod.Handler
    class Handler(OrigHandler):
        def do_GET(self, head=False):
            parsed = mod.urllib.parse.urlsplit(self.path)
            if parsed.path == "/__test/rng_state":
                scn = SCEN["active"]
                self._json(200, {
                    "scenario": scn["scenario"],
                    "config": {k: {"value": v[0], "source": v[1]} for k, v in scn["config"].items()},
                    "requests": mod.STATE["requests"],
                    "scn_requests": scn["requests"],
                    "random": recompute_random(scn),
                    "fault": scn["fault"],
                }, head=head)
                return
            return super().do_GET(head=head)
        def do_POST(self):
            parsed = mod.urllib.parse.urlsplit(self.path)
            if parsed.path == "/__test/rng_scenario":
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}
                name = body.get("name") or "Q1_auto"
                scn = SCEN["active"] if body.get("no_reset") else scenario_default(name)
                if name == "Q2_absent":
                    scn["config"]["random.fallback_order"] = (None, "default")
                    scn["providers"]["ibm_quantum"]["reserve"] = 0
                    scn["providers"]["anu"]["reserve"] = 0
                    scn["providers"]["lfdr"]["reserve"] = 3
                elif name == "Q10_manual":
                    scn["config"]["random.fallback_order"] = (["lfdr", "anu"], "global")
                    scn["providers"]["ibm_quantum"]["reserve"] = 1
                elif name == "Q3_only_anu":
                    scn["config"]["random.fallback_order"] = (["anu"], "global")
                    scn["providers"]["anu"]["reserve"] = 2
                    scn["providers"]["lfdr"]["reserve"] = 3
                elif name == "Q4_off":
                    scn["config"]["random.fallback_enabled"] = (False, "global")
                    scn["config"]["random.fallback_order"] = (["anu", "lfdr"], "global")
                    scn["providers"]["ibm_quantum"]["reserve"] = 0
                elif name == "Q9_split":
                    scn["config"]["random.primary_provider"] = ("anu", "global")
                    scn["config"]["random.fallback_order"] = (["ibm_quantum"], "global")
                    scn["providers"]["anu"]["reserve"] = 10
                    scn["providers"]["lfdr"]["reserve"] = 1500
                    scn["providers"]["ibm_quantum"]["reserve"] = 0
                elif name.startswith("Q11"):
                    scn["quantum"] = q11_quantum("scheduled" if name == "Q11_scheduled" else "overdue")
                    scn["providers"]["ibm_quantum"]["reserve"] = 0
                    scn["providers"]["anu"]["reserve"] = 2
                    scn["providers"]["lfdr"]["reserve"] = 3
                if body.get("fail_next_save"):
                    scn["fault"]["fail_next_save"] = True
                if "config" in body and isinstance(body["config"], dict):
                    for k, v in body["config"].items():
                        if k in scn["config"]:
                            scn["config"][k] = [v, "global" if v is not None else "default"]
                SCEN["active"] = scn
                mod.STATE["requests"].clear()
                self._json(200, {"ok": True, "scenario": name, "random": recompute_random(scn)})
                return
            return super().do_POST()

    # reset base state after extensions
    mod.reset_state()
    srv = mod.ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    print("R05B QRNG fixture: http://%s:%d/web/" % (args.host, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
