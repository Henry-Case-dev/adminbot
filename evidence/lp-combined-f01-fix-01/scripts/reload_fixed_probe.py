#!/usr/bin/env python3
"""F-01 fix proof over real HTTP on the isolated local real-app stand.

Checks:
  1. POST op-1 V1 applies V1 and creates revision rev1.
  2. POST op-1 V2 (simulated page reload reusing op-1) -> explicit HTTP 409
     operation_id_conflict, server value/revision stay V1/rev1.
  3. Exact retry of POST op-1 V1 stays idempotent (same response, same rev).
  4. POST unique op-page2-1 V2 applies V2 and creates new revision rev2.
"""
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:47993").rstrip("/")
META = json.loads(Path(os.environ.get(
    "STAND_META", "/tmp/opencode/lp-f01-stand/meta.json")).read_text())
OUT = Path(__file__).resolve().parents[1]
INIT = META["init_data_owner"]
CHAT = int(META["chats"][1]["chat_id"])
KEY = "prompts.checkup_system_prompt"


def call(method, path, body=None, chat_id=None):
    url = BASE + path
    headers = {"X-Telegram-Init-Data": INIT}
    if chat_id is not None:
        headers["X-Chat-Id"] = str(chat_id)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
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


def config_item():
    _st, cfg = call("GET", "/api/config", chat_id=CHAT)
    it = next(i for i in cfg["items"] if i["key"] == KEY)
    return it, cfg.get("updated_at")


def versions():
    st, view = call("GET", "/api/prompts/" + KEY + "/versions", chat_id=CHAT)
    assert st == 200, (st, view)
    return view


def sha12(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


it0, tok0 = config_item()
if it0.get("chat_source") == "chat":
    url = (BASE + "/api/config/chat/" + KEY + "?expected_updated_at="
           + urllib.parse.quote(str(tok0)))
    req = urllib.request.Request(url, method="DELETE", headers={
        "X-Telegram-Init-Data": INIT, "X-Chat-Id": str(CHAT)})
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        pass
it0, tok0 = config_item()

v1 = "F-01 FIX V1\nПЕРВАЯ ПРАВКА ДО RELOAD"
v2 = "F-01 FIX V2\nВТОРАЯ ПРАВКА ПОСЛЕ RELOAD"
body1 = {"items": [{"key": KEY, "value": v1}],
         "updated_at": tok0, "operation_id": "op-1"}
st1, r1 = call("POST", "/api/config", chat_id=CHAT, body=body1)
it1, tok1 = config_item()
view1 = versions()
rev1 = view1.get("effective_revision_id")

# Simulated reload: page nonce resets _opSeq to 0 on base candidate -> op-1 again.
body2_same_op = {"items": [{"key": KEY, "value": v2}],
                 "updated_at": tok1, "operation_id": "op-1"}
st2, r2 = call("POST", "/api/config", chat_id=CHAT, body=body2_same_op)
it2, tok2 = config_item()
view2 = versions()
rev2_still = view2.get("effective_revision_id")

# Exact retry of the original request must remain idempotent.
st_retry, r_retry = call("POST", "/api/config", chat_id=CHAT, body=body1)
it_retry, tok_retry = config_item()
view_retry = versions()

# New page nonce -> unique operation_id applies V2 and creates new revision.
body3 = {"items": [{"key": KEY, "value": v2}],
         "updated_at": tok2, "operation_id": "op-page2-1"}
st3, r3 = call("POST", "/api/config", chat_id=CHAT, body=body3)
it3, tok3 = config_item()
view3 = versions()
rev3 = view3.get("effective_revision_id")
history_rev_ids = {r.get("revision_id")
                   for r in (view3.get("revisions") or [])}
snap1 = ((r1.get("prompt_snapshots") or [{}])[0]
         if isinstance(r1, dict) else {})
snap3 = ((r3.get("prompt_snapshots") or [{}])[0]
         if isinstance(r3, dict) else {})

detail2 = r2.get("detail") if isinstance(r2, dict) else None
checks = {
    "post1_applies_v1": st1 == 200 and it1.get("value") == v1,
    "post2_same_op_changed_payload_conflicts":
        st2 == 409 and isinstance(detail2, dict)
        and detail2.get("code") == "operation_id_conflict",
    "post2_does_not_apply_or_create_revision":
        it2.get("value") == v1 and rev2_still == rev1,
    "exact_retry_idempotent":
        st_retry == 200 and r_retry == r1
        and it_retry.get("value") == v1
        and view_retry.get("effective_revision_id") == rev1,
    "unique_op_applies_v2": st3 == 200 and it3.get("value") == v2,
    "unique_op_creates_new_revision":
        bool(rev3) and rev3 != rev1,
    "both_revisions_preserved_in_history":
        rev1 in history_rev_ids and rev3 in history_rev_ids,
    "revision_hashes_match_values":
        snap1.get("sha256_12") == sha12(v1)
        and snap3.get("sha256_12") == sha12(v2),
}
summary = {
    "product_worktree_head": META.get("head"),
    "chat_id": CHAT,
    "key": KEY,
    "post1": {"status": st1, "response": r1,
              "value_matches_v1": it1.get("value") == v1,
              "effective_revision_id": rev1},
    "post2_same_op_changed_payload": {
        "status": st2, "response": r2,
        "value_matches_v1": it2.get("value") == v1,
        "effective_revision_id": rev2_still},
    "retry_original": {
        "status": st_retry, "same_response": r_retry == r1,
        "value_matches_v1": it_retry.get("value") == v1,
        "effective_revision_id": view_retry.get("effective_revision_id")},
    "post3_new_op_v2": {
        "status": st3, "response": r3,
        "value_matches_v2": it3.get("value") == v2,
        "effective_revision_id": rev3},
    "checks": checks,
    "all_pass": all(checks.values()),
}
lines = [
    "F-01 fix HTTP reproduction on isolated local real-app stand",
    "product_worktree_head=" + str(META.get("head")),
    f"chat_id={CHAT} key={KEY}",
    f"POST#1 op-1 V1 status={st1} rev={rev1} value_matches_v1={it1.get('value') == v1}",
    f"POST#2 op-1 V2 status={st2} detail={json.dumps(detail2, ensure_ascii=False)} value_matches_v1={it2.get('value') == v1} rev_unchanged={rev2_still == rev1}",
    f"RETRY op-1 V1 status={st_retry} same_response={r_retry == r1} rev_unchanged={view_retry.get('effective_revision_id') == rev1}",
    f"POST#3 op-page2-1 V2 status={st3} rev={rev3} new_revision={rev3 != rev1} value_matches_v2={it3.get('value') == v2}",
    f"CHECKS {json.dumps(checks, ensure_ascii=False)}",
    f"OBSERVED all_pass={summary['all_pass']}",
]
(OUT / "checks" / "reload-idempotency-fixed.txt").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")
(OUT / "raw" / "reload-idempotency-fixed.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("\n".join(lines))
raise SystemExit(0 if summary["all_pass"] else 1)
