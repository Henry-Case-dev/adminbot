#!/usr/bin/env python3
"""Focused reproduction for F-01: server operation_id cache reuse silently skips a save."""
import json, os, urllib.request, urllib.error, urllib.parse
from pathlib import Path

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:47993").rstrip("/")
META = json.loads(Path(os.environ.get("STAND_META", "/tmp/opencode/lp-combined-visual-accept-01/keys/meta.json")).read_text())
OUT = Path(__file__).resolve().parents[1]
INIT = META["init_data_owner"]
CHAT = int(META["chats"][1]["chat_id"])  # unused chat B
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
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: return e.code, json.loads(raw)
        except Exception: return e.code, {"raw": raw.decode("utf-8","replace")[:300]}

def item():
    st, cfg = call("GET", "/api/config", chat_id=CHAT)
    it = next(i for i in cfg["items"] if i["key"] == KEY)
    return it, cfg.get("updated_at")

it0, tok0 = item()
if it0.get("chat_source") == "chat":
    st, _ = call("DELETE", "/api/config/chat/" + KEY, chat_id=CHAT)
    # use token param for DELETE
    url = BASE + "/api/config/chat/" + KEY + "?expected_updated_at=" + urllib.parse.quote(str(tok0))
    req = urllib.request.Request(url, method="DELETE", headers={"X-Telegram-Init-Data": INIT, "X-Chat-Id": str(CHAT)})
    try: urllib.request.urlopen(req, timeout=30).read()
    except Exception: pass
it0, tok0 = item()
v1 = "F-01 REPRO V1\nПРОВЕРКА ИДЕМПОТЕНТНОСТИ"
v2 = "F-01 REPRO V2\nВТОРАЯ ПРАВКА ПОСЛЕ RELOAD"
st1, r1 = call("POST", "/api/config", chat_id=CHAT, body={
    "items": [{"key": KEY, "value": v1}],
    "updated_at": tok0, "operation_id": "op-1"})
it1, tok1 = item()
st2, r2 = call("POST", "/api/config", chat_id=CHAT, body={
    "items": [{"key": KEY, "value": v2}],
    "updated_at": tok1, "operation_id": "op-1"})
it2, tok2 = item()
st3, r3 = call("POST", "/api/config", chat_id=CHAT, body={
    "items": [{"key": KEY, "value": v2}],
    "updated_at": tok2, "operation_id": "op-2-unique"})
it3, tok3 = item()
lines = [
    "F-01 reproduction: same operation_id 'op-1' after page reload (frontend _opSeq resets to 0)",
    f"chat_id={CHAT} key={KEY}",
    f"initial chat_source={it0.get('chat_source')!r}",
    f"POST#1 op-1 status={st1} response={json.dumps(r1, ensure_ascii=False)} value_matches_v1={it1.get('value') == v1}",
    f"POST#2 op-1 (reload) status={st2} response={json.dumps(r2, ensure_ascii=False)} value_matches_v2={it2.get('value') == v2} value_len={len(it2.get('value') or '')}",
    f"POST#3 op-2-unique status={st3} response={json.dumps(r3, ensure_ascii=False)} value_matches_v2={it3.get('value') == v2}",
    f"OBSERVED: second_reload_save_persisted={it2.get('value') == v2}; unique_op_persisted={it3.get('value') == v2}",
]
(OUT / "checks" / "reload-idempotency-repro.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
(OUT / "raw" / "reload-idempotency-repro.json").write_text(json.dumps({
    "candidate": "ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab",
    "candidate_tree": "9d50edf66abdd96ae37e10f91f348de6c2400a32",
    "post1": {"status": st1, "response": r1},
    "post2_reload_same_op": {"status": st2, "response": r2,
                             "value_matches_v2": it2.get("value") == v2,
                             "value_len": len(it2.get("value") or "")},
    "post3_unique_op": {"status": st3, "response": r3,
                        "value_matches_v2": it3.get("value") == v2},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("\n".join(lines))
