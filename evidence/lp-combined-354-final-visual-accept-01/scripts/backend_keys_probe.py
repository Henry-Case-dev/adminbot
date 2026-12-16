#!/usr/bin/env python3
"""All supported per-chat prompt keys over real HTTP on isolated combined stand."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48013").rstrip("/")
META = json.loads(Path(os.environ.get(
    "STAND_META", "/tmp/opencode/lp-combined-354-final-visual-accept-01/keys/meta.json")).read_text())
OUT = Path(__file__).resolve().parents[1]
INIT = META["init_data_owner"]
CHAT = int(META["chats"][0]["chat_id"])
WORKTREE = Path(META["worktree"])
sys.path.insert(0, str(WORKTREE))


class Api:
    def __init__(self):
        self.base = BASE

    def _call(self, method, path, body=None, chat_id=None, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"X-Telegram-Init-Data": INIT}
        if chat_id is not None:
            headers["X-Chat-Id"] = str(chat_id)
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except Exception:
                return exc.code, {"raw": raw.decode("utf-8", "replace")[:300]}

    def headers(self, chat_id=None):
        return {"X-Telegram-Init-Data": INIT,
                "X-Chat-Id": str(chat_id) if chat_id is not None else ""}

    def config(self, chat_id=None):
        st, out = self._call("GET", "/api/config", chat_id=chat_id)
        if st != 200:
            raise RuntimeError(f"config GET failed {st} {out}")
        return out

    def prompt_item(self, chat_id, key):
        for it in self.config(chat_id).get("items") or []:
            if it.get("key") == key:
                return it
        raise KeyError(key)

    def chat_token(self, chat_id):
        return self.config(chat_id)["updated_at"]

    def save_global(self, key, value):
        st, out = self._call("POST", "/api/config", body={
            "items": [{"key": key, "value": value}]})
        if st != 200:
            raise RuntimeError(f"save_global {key} failed {st} {out}")
        return out

    def save_chat(self, chat_id, key, value, expected=None):
        if expected is None:
            expected = self.chat_token(chat_id)
        st, out = self._call("POST", "/api/config", chat_id=chat_id, body={
            "items": [{"key": key, "value": value}],
            "updated_at": expected})
        if st != 200:
            raise RuntimeError(f"save_chat {key} failed {st} {out}")
        return out

    def versions(self, key, chat_id=None):
        st, out = self._call("GET", "/api/prompts/" + key + "/versions",
                             chat_id=chat_id)
        if st != 200:
            raise RuntimeError(f"versions {key} failed {st} {out}")
        return out

    def inherit_api(self, chat_id, key):
        token = self.chat_token(chat_id)
        return self._call("DELETE", "/api/config/chat/" + key, chat_id=chat_id,
                          params={"expected_updated_at": token})

    def state(self):
        st, out = self._call("GET", "/__stand__/state")
        if st != 200:
            raise RuntimeError(f"state failed {st}")
        return out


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
    api = Api()
    keys = visible_chat_prompt_keys()
    results = []
    for key, widget, opts in keys:
        checks = []

        def add(name, ok, details=""):
            checks.append({"name": name, "ok": bool(ok), "details": details})

        if widget == "select" and opts:
            gval, lval, lval2 = opts[0], opts[1], opts[min(2, len(opts) - 1)]
        else:
            gval = f"ГЛОБАЛЬНЫЙ ПРОМПТ {key}\nОБЪЁМ: до {{max_symbols}} символов."
            lval = f"ЛОКАЛЬНЫЙ ПРОМПТ ЧАТА {key}\nОБЪЁМ: до {{max_symbols}} символов."
            lval2 = f"ЛОКАЛЬНЫЙ ПРОМПТ ЧАТА {key} (2)\nОБЪЁМ: до {{max_symbols}} символов."
        api.save_global(key, gval)
        api.save_chat(CHAT, key, lval)
        v0 = api.versions(key, CHAT)
        local_rev = v0.get("effective_revision_id")
        add("local override created/active",
            v0.get("effective_origin") == "chat_override"
            and v0.get("effective_status") == "matched" and bool(local_rev),
            {k: v0.get(k) for k in ("effective_origin", "effective_status",
                                    "effective_revision_id")})
        add("config item shows local value",
            api.prompt_item(CHAT, key)["value"] == lval)
        st_del, del_body = api.inherit_api(CHAT, key)
        add("DELETE inherit returns 200 canonical body",
            st_del == 200 and del_body.get("journal") == "chat_inherit_reset"
            and del_body.get("inherits_global") is True,
            {"status": st_del, "body": del_body})
        add("override removed and global not copied/changed",
            key not in api.state()["chat_profiles"][str(CHAT)]["overrides"]
            and api.prompt_item(CHAT, key)["global_value"] == gval,
            {"overrides": api.state()["chat_profiles"][str(CHAT)]["overrides"],
             "global": api.prompt_item(CHAT, key)["global_value"]})
        v1 = api.versions(key, CHAT)
        revs1 = {x["revision_id"] for x in (v1.get("revisions") or [])}
        acts1 = v1.get("activations") or []
        inh = next((e for e in acts1 if e.get("kind") == "chat_inherit_reset"), None)
        add("inherited effective origin global + history retained",
            v1.get("effective_origin") == "global"
            and v1.get("effective_status") == "matched"
            and local_rev in revs1 and bool(inh),
            {"origin": v1.get("effective_origin"),
             "status": v1.get("effective_status")})
        add("inherit event label/reason/revision",
            bool(inh) and inh.get("source_label") == "переход к наследованию"
            and "собственная версия чата сохранена" in (inh.get("reason_text") or "")
            and inh.get("revision_id") == local_rev, inh)
        token = api.chat_token(CHAT)
        st_act, act_body = api._call(
            "POST", "/api/prompts/" + key + "/activate", chat_id=CHAT,
            body={"revision_id": local_rev, "expected_updated_at": token})
        add("restore local revision via activate returns 200 applied",
            st_act == 200 and act_body.get("applied") is True,
            {"status": st_act, "body": act_body})
        add("restored override equals local, global unchanged",
            api.prompt_item(CHAT, key)["value"] == lval
            and api.prompt_item(CHAT, key)["global_value"] == gval)
        v2 = api.versions(key, CHAT)
        rb = next((e for e in (v2.get("activations") or [])
                   if e.get("kind") == "manual_rollback"
                   and e.get("revision_id") == local_rev), None)
        add("restore event and chat-override effective state",
            v2.get("effective_origin") == "chat_override" and bool(rb)
            and rb.get("source_label") == "восстановлена сохранённая версия",
            {"origin": v2.get("effective_origin"),
             "event": rb.get("source_label") if rb else None})
        api.save_chat(CHAT, key, lval2)
        v3 = api.versions(key, CHAT)
        add("new own version can be saved again",
            api.prompt_item(CHAT, key)["value"] == lval2
            and v3.get("effective_origin") == "chat_override"
            and v3.get("effective_status") == "matched",
            {"origin": v3.get("effective_origin")})
        results.append({"key": key, "widget": widget, "checks": checks})
    failed = [c for r in results for c in r["checks"] if not c["ok"]]
    out = {
        "tool": "real HTTP API probe on isolated combined stand",
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "keys_count": len(keys),
        "checks": sum(len(r["checks"]) for r in results),
        "failed_checks": len(failed),
        "failures": failed,
        "results": results,
    }
    (OUT / "json" / "backend_all_keys.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "checks" / "backend-all-keys.txt").write_text(
        f"keys={len(keys)} checks={out['checks']} failed={len(failed)}\n"
        + "".join(f"FAIL {f['name']}: {str(f['details'])[:300]}\n" for f in failed),
        encoding="utf-8")
    print(f"KEYS={len(keys)} CHECKS={out['checks']} FAILED={len(failed)}")
    for f in failed:
        print("FAIL:", f["name"], str(f["details"])[:300])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
