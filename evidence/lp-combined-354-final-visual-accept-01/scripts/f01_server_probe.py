#!/usr/bin/env python3
"""Independent F-01 server contract probe on isolated combined candidate stand.

Proves: same operation_id+payload retry is idempotent; same operation_id with a
different payload returns explicit 409 operation_id_conflict without write; a
new page-style operation id applies V2 and creates a new revision preserving V1.
"""
import json, os, urllib.request, urllib.error, urllib.parse
from pathlib import Path

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48013").rstrip("/")
META = json.loads(Path(os.environ.get(
    "STAND_META", "/tmp/opencode/lp-combined-354-final-visual-accept-01/keys/meta.json")).read_text())
OUT = Path(__file__).resolve().parents[1]
INIT = META["init_data_owner"]
CHAT = int(META["chats"][1]["chat_id"])  # unused chat B
KEY = "prompts.checkup_system_prompt"


def call(method, path, body=None, chat_id=None, params=None):
    url = BASE + path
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
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw.decode("utf-8", "replace")[:300]}


def chat_item(chat_id=CHAT):
    st, cfg = call("GET", "/api/config", chat_id=chat_id)
    it = next(i for i in cfg["items"] if i["key"] == KEY)
    return it, cfg.get("updated_at")


def versions(chat_id=CHAT):
    st, out = call("GET", "/api/prompts/" + KEY + "/versions", chat_id=chat_id)
    if st != 200:
        raise RuntimeError(f"versions failed {st} {out}")
    return out


checks = []


def check(name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


it0, tok0 = chat_item()
if it0.get("chat_source") == "chat":
    call("DELETE", "/api/config/chat/" + KEY, chat_id=CHAT,
         params={"expected_updated_at": tok0})
    it0, tok0 = chat_item()
global_before = it0.get("global_value")
v0 = versions()
revs0 = len(v0.get("revisions") or [])
acts0 = len(v0.get("activations") or [])

V1 = "F-01 FIXED PROBE V1\nПЕРВАЯ ПРАВКА"
V2 = "F-01 FIXED PROBE V2\nВТОРАЯ ПРАВКА ПОСЛЕ RELOAD"
OP1 = "op-probe-page1-1"
OP2 = "op-probe-page2-1"

body1 = {"items": [{"key": KEY, "value": V1}], "updated_at": tok0,
         "operation_id": OP1}
st1, r1 = call("POST", "/api/config", chat_id=CHAT, body=body1)
it1, tok1 = chat_item()
v1 = versions()
rev1 = v1.get("effective_revision_id")
check("first_save_applied", st1 == 200 and it1.get("value") == V1 and bool(rev1)
      and it1.get("chat_source") == "chat",
      {"status": st1, "value_len": len(it1.get("value") or ""), "rev1": rev1})

# same operation_id + same payload/token => cached result, no new revision/event
st_r, r_retry = call("POST", "/api/config", chat_id=CHAT, body=body1)
it_r, tok_r = chat_item()
v_r = versions()
check("same_payload_retry_idempotent",
      st_r == 200 and r_retry == r1 and it_r.get("value") == V1
      and tok_r == tok1
      and len(v_r.get("revisions") or []) == revs0 + 1
      and len(v_r.get("activations") or []) == acts0 + 1,
      {"status": st_r, "response_equal": r_retry == r1,
       "revisions": len(v_r.get("revisions") or []),
       "activations": len(v_r.get("activations") or [])})

# same operation_id + different payload => explicit 409 operation_id_conflict, no write
st_c, r_conflict = call("POST", "/api/config", chat_id=CHAT, body={
    "items": [{"key": KEY, "value": V2}], "updated_at": tok1,
    "operation_id": OP1})
it_c, tok_c = chat_item()
v_c = versions()
detail_c = r_conflict.get("detail") if isinstance(r_conflict, dict) else None
check("mismatched_reused_op_409_conflict",
      st_c == 409 and isinstance(detail_c, dict)
      and detail_c.get("code") == "operation_id_conflict"
      and detail_c.get("applied") == [],
      {"status": st_c, "detail": detail_c})
check("conflict_performs_no_write",
      it_c.get("value") == V1 and tok_c == tok1
      and len(v_c.get("revisions") or []) == revs0 + 1
      and len(v_c.get("activations") or []) == acts0 + 1,
      {"value_len": len(it_c.get("value") or ""), "tok_same": tok_c == tok1,
       "revisions": len(v_c.get("revisions") or [])})

# new page-style operation id with V2 applies and creates a new revision
st2, r2 = call("POST", "/api/config", chat_id=CHAT, body={
    "items": [{"key": KEY, "value": V2}], "updated_at": tok1,
    "operation_id": OP2})
it2, tok2 = chat_item()
v2 = versions()
rev2 = v2.get("effective_revision_id")
revs2 = {r.get("revision_id") for r in (v2.get("revisions") or [])}
check("new_page_op_applies_v2",
      st2 == 200 and it2.get("value") == V2
      and it2.get("chat_source") == "chat"
      and bool(rev2) and rev2 != rev1 and rev1 in revs2 and rev2 in revs2
      and len(v2.get("revisions") or []) == revs0 + 2
      and len(v2.get("activations") or []) == acts0 + 2,
      {"status": st2, "value_len": len(it2.get("value") or ""),
       "rev1": rev1, "rev2": rev2,
       "revisions": len(v2.get("revisions") or [])})
check("global_prompt_untouched_by_chat_probe",
      it2.get("global_value") == global_before,
      {"global_unchanged": it2.get("global_value") == global_before})

failed = [c for c in checks if not c["ok"]]
out = {
    "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
    "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
    "chat_id": CHAT, "key": KEY, "operation_ids": [OP1, OP2],
    "all_pass": not failed,
    "checks_total": len(checks),
    "checks_failed": len(failed),
    "checks": checks,
    "responses": {"save_v1": r1, "retry_same": r_retry,
                  "reused_changed_payload": r_conflict, "save_v2": r2},
    "revisions": {"rev1": rev1, "rev2": rev2},
}
(OUT / "checks" / "f01-server-probe.txt").write_text(
    f"F-01 fixed server probe candidate=c14067c2da9160f0bd863d94dc60af9224dfd406\n"
    f"checks={len(checks)} failed={len(failed)} all_pass={not failed}\n"
    + "".join(f"{'PASS' if c['ok'] else 'FAIL'} {c['name']}: "
              f"{json.dumps(c['detail'], ensure_ascii=False)[:400]}\n" for c in checks),
    encoding="utf-8")
(OUT / "raw" / "f01-server-probe.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"F01_PROBE checks={len(checks)} failed={len(failed)} all_pass={not failed}")
for c in checks:
    print(("PASS " if c["ok"] else "FAIL ") + c["name"] + " " +
          json.dumps(c["detail"], ensure_ascii=False)[:300])
raise SystemExit(0 if not failed else 1)
