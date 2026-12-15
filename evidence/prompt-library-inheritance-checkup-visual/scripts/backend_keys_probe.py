#!/usr/bin/env python3
"""Real HTTP backend probe across ALL supported per-chat prompt keys."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORKTREE))
from common import Api  # noqa: E402
from stand import CHAT_A  # noqa: E402


def visible_chat_prompt_keys():
    from services import param_catalog as pc
    from services import prompt_registry as pr
    keys = []
    for key in sorted(k for k in pc.REGISTRY if k.startswith("prompts.")):
        spec = pc.REGISTRY[key]
        if not spec.per_chat or spec.hidden:
            continue
        block = pr.by_pg_key(key)
        if block is None or not block.pg_key:
            continue
        keys.append((key, spec.widget, list(spec.select_options or ())))
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:47841")
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    api = Api(args.base)
    api.reset()
    keys = visible_chat_prompt_keys()
    results = []
    for key, widget, opts in keys:
        checks = []

        def add(name, ok, details=""):
            checks.append({"name": name, "ok": bool(ok),
                           "details": details})

        if widget == "select" and opts:
            gval, lval, lval2 = opts[0], opts[1], opts[min(2, len(opts)-1)]
        else:
            gval = f"ГЛОБАЛЬНЫЙ ПРОМПТ {key}\nОБЪЁМ: до {{max_symbols}} символов."
            lval = f"ЛОКАЛЬНЫЙ ПРОМПТ ЧАТА {key}\nОБЪЁМ: до {{max_symbols}} символов."
            lval2 = f"ЛОКАЛЬНЫЙ ПРОМПТ ЧАТА {key} (2)\nОБЪЁМ: до {{max_symbols}} символов."
        global_before = api.prompt_item(CHAT_A, key)["global_value"]
        api.save_global(key, gval)
        api.save_chat(CHAT_A, key, lval)
        v0 = api.versions(key, CHAT_A)
        local_rev = v0.get("effective_revision_id")
        add("local override created/active", v0.get("effective_origin") == "chat_override"
            and v0.get("effective_status") == "matched" and bool(local_rev),
            {k: v0.get(k) for k in ("effective_origin", "effective_status",
                                    "effective_revision_id")})
        add("config item shows local value",
            api.prompt_item(CHAT_A, key)["value"] == lval,
            {"value_len": len(str(api.prompt_item(CHAT_A, key)["value"]))})
        # inherit via canonical DELETE with optimistic token
        r = api.inherit_api(CHAT_A, key)
        add("DELETE inherit returns 200 canonical body",
            r.status_code == 200 and r.json().get("journal") == "chat_inherit_reset"
            and r.json().get("inherits_global") is True,
            {"status": r.status_code, "body": r.json() if r.ok else r.text[:300]})
        add("override removed and global not copied/changed",
            key not in api.state()["chat_profiles"][str(CHAT_A)]["overrides_keys"]
            and api.prompt_item(CHAT_A, key)["global_value"] == gval,
            {"overrides": api.state()["chat_profiles"][str(CHAT_A)]["overrides_keys"]})
        v1 = api.versions(key, CHAT_A)
        revs1 = {x["revision_id"] for x in (v1.get("revisions") or [])}
        acts1 = v1.get("activations") or []
        inh = next((e for e in acts1 if e.get("kind") == "chat_inherit_reset"), None)
        add("inherited effective origin global + history retained",
            v1.get("effective_origin") == "global"
            and v1.get("effective_status") == "matched"
            and local_rev in revs1 and bool(inh),
            {"origin": v1.get("effective_origin"),
             "status": v1.get("effective_status"),
             "local_rev": local_rev, "revs": len(revs1)})
        add("inherit event label/reason/revision",
            bool(inh)
            and inh.get("source_label") == "переход к наследованию"
            and "собственная версия чата сохранена" in (inh.get("reason_text") or "")
            and inh.get("revision_id") == local_rev,
            inh)
        # restore local version from history
        token = api.chat_token(CHAT_A)
        rr = api.s.post(api.base + "/api/prompts/" + key + "/activate",
                        headers=api.headers(CHAT_A),
                        json={"revision_id": local_rev,
                              "expected_updated_at": token}, timeout=30)
        add("restore local revision via activate returns 200 applied",
            rr.status_code == 200 and rr.json().get("applied") is True,
            {"status": rr.status_code, "body": rr.text[:300]})
        add("restored override equals local, global unchanged",
            api.prompt_item(CHAT_A, key)["value"] == lval
            and api.prompt_item(CHAT_A, key)["global_value"] == gval,
            {"value_matches": api.prompt_item(CHAT_A, key)["value"] == lval})
        v2 = api.versions(key, CHAT_A)
        rb = next((e for e in (v2.get("activations") or [])
                   if e.get("kind") == "manual_rollback"
                   and e.get("revision_id") == local_rev), None)
        add("restore event and chat-override effective state",
            v2.get("effective_origin") == "chat_override"
            and bool(rb)
            and rb.get("source_label") == "восстановлена сохранённая версия",
            {"origin": v2.get("effective_origin"),
             "event": rb.get("source_label") if rb else None})
        # create own version again via existing save endpoint
        api.save_chat(CHAT_A, key, lval2)
        v3 = api.versions(key, CHAT_A)
        add("new own version can be saved again",
            api.prompt_item(CHAT_A, key)["value"] == lval2
            and v3.get("effective_origin") == "chat_override"
            and v3.get("effective_status") == "matched",
            {"origin": v3.get("effective_origin"),
             "status": v3.get("effective_status")})
        results.append({"key": key, "widget": widget, "checks": checks})
    failed = [c for r in results for c in r["checks"] if not c["ok"]]
    out = {
        "candidate_source_commit": "539dca5aba913ccdf72159dd764bb9cc96d2ea99",
        "evidence_branch_head": "6674162e5fc7bd1e5481b32d6362b02725d99240",
        "keys_count": len(keys),
        "checks": sum(len(r["checks"]) for r in results),
        "failed_checks": len(failed),
        "failures": failed,
        "results": results,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print("KEYS=%d CHECKS=%d FAILED=%d" % (
        len(keys), out["checks"], len(failed)))
    for f in failed:
        print("FAIL:", f["name"], str(f["details"])[:300])
    if failed:
        return 1
    print("BACKEND-ALL-KEYS-OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
