"""Row-level analysis of the decoded live payloads (2.58.257)."""
import json
import pathlib
import sys

BASE = pathlib.Path(__file__).parent
P = BASE / "payloads"
OUT = BASE / "live-analysis.json"
DEPLOYED_SHA = "9516c912554bb1062f62a63b6689f418c1cb5425"
MAIN_PID = 861259


def load(name):
    p = P / (name + ".json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    out = {"deployed_sha": DEPLOYED_SHA}
    diag = load("selfdiag_admin")
    status = load("status_admin")
    policy = load("policy_admin")
    explain = load("policy_explain_admin")

    if diag:
        rt = diag.get("runtime") or {}
        an = diag.get("analytics") or {}
        res = diag.get("resources") or {}
        samples = res.get("samples") or []
        out["d6_12"] = {
            "available": diag.get("available"),
            "runtime_type": rt.get("runtime_type"),
            "pid": rt.get("pid"),
            "pid_matches_main": rt.get("pid") == MAIN_PID,
            "started_at": rt.get("started_at"),
            "uptime_seconds": rt.get("uptime_seconds"),
            "uptime_is_int": isinstance(rt.get("uptime_seconds"), int),
            "deployed_sha": rt.get("deployed_sha"),
            "deployed_sha_matches": rt.get("deployed_sha") == DEPLOYED_SHA,
            "checkout_sha": rt.get("checkout_sha"),
            "dirty": rt.get("dirty"),
            "identity_source": rt.get("identity_source"),
            "local_source_verification": rt.get("local_source_verification"),
            "runtime_keys": sorted(rt.keys()),
            "sources": len(diag.get("sources") or []),
            "sources_status": sorted({str(s.get("status"))
                                      for s in (diag.get("sources") or [])}),
            "last_observed_present": any(
                s.get("last_observed") for s in (diag.get("sources") or [])),
            "missing_evidence": (diag.get("missing_evidence") or {}).get("count"),
            "code_check": diag.get("code_check"),
            "jobs_keys": sorted((diag.get("jobs") or {}).keys())
            if isinstance(diag.get("jobs"), dict) else None,
            "resources_available": res.get("available"),
            "storage_text_present": bool(diag.get("storage_text")),
        }
        out["d6_19"] = {
            "incidents": an.get("incidents"),
            "incidents_by_subsystem": (
                (an.get("incidents") or {}).get("by_subsystem") or []),
            "observed_vs_hypothesis": an.get("observed_vs_hypothesis"),
            "golden_eval": an.get("golden_eval"),
            "golden_code_matches_deployed": (
                (an.get("golden_eval") or {}).get("code_sha") == DEPLOYED_SHA),
            "code_checks": an.get("code_checks"),
            "event_counts": an.get("event_counts"),
        }
        out["d6_20"] = {
            "samples_in_payload": len(samples),
            "first_sample_ts": samples[0].get("ts") if samples else None,
            "last_sample_ts": samples[-1].get("ts") if samples else None,
            "sample_pids": sorted({s.get("pid") for s in samples}),
            "sample_versions": sorted({str(s.get("app_version"))
                                       for s in samples}),
            "process_segments": res.get("process_segments"),
            "db_growth": an.get("db_growth"),
            "queue_growth": an.get("queue_growth"),
            "resources_db": res.get("db"),
        }
        out["selfdiag_top_keys"] = sorted(diag.keys())
        out["analytics_keys"] = sorted(an.keys())

    if status:
        bot = status.get("bot") or {}
        out["status"] = {"uptime_seconds": bot.get("uptime_seconds"),
                         "started_at": bot.get("started_at"),
                         "version": bot.get("version"),
                         "state": bot.get("state")}
    if diag and status:
        a = out["d6_12"]["uptime_seconds"]
        b = out["status"]["uptime_seconds"]
        out["uptime_delta_s"] = (round(abs((b or 0) - (a or 0)), 1)
                                 if a is not None and b is not None else None)
        out["started_at_equal"] = (out["d6_12"]["started_at"]
                                   == out["status"]["started_at"])

    if policy:
        items_raw = policy.get("items")
        if isinstance(items_raw, dict):
            items = list(items_raw.values())
            item_ids = list(items_raw.keys())
        else:
            items = items_raw or []
            item_ids = [i.get("capability") or i.get("id") for i in items]
        out["policy"] = {
            "top_keys": sorted(policy.keys()),
            "items": len(items),
            "item_keys": sorted(items[0].keys()) if items else [],
            "capabilities": item_ids,
            "roles": policy.get("roles"),
            "actions": policy.get("actions"),
            "effective_state": policy.get("effective_state"),
            "secret_policy": policy.get("secret_policy"),
            "generation": policy.get("generation"),
            "first_item": items[0] if items else None,
        }
    if explain:
        out["policy_explain"] = explain

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(json.dumps(out.get("d6_12", {}), ensure_ascii=False, indent=1))
    print("uptime delta", out.get("uptime_delta_s"),
          "started_equal", out.get("started_at_equal"))
    print(json.dumps(out.get("d6_19", {}), ensure_ascii=False, indent=1)[:1600])
    print(json.dumps(out.get("d6_20", {}), ensure_ascii=False, indent=1)[:1200])
    print("policy items", out.get("policy", {}).get("items"),
          "keys", out.get("policy", {}).get("item_keys"))
    print("caps", out.get("policy", {}).get("capabilities"))
    print("actions", out.get("policy", {}).get("actions"))
    print("roles", out.get("policy", {}).get("roles"))
    print("effective_state", out.get("policy", {}).get("effective_state"))
    print("explain", json.dumps(out.get("policy_explain"), ensure_ascii=False)[:800])


if __name__ == "__main__":
    main()
