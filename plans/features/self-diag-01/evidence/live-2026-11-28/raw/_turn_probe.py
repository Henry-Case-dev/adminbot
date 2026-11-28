"""SELF-DIAG-01 live read-only probe #2 (2026-11-28): last real direct-chat
turns on 2.58.274 (SD1-SEM-08 context follow-up) — GET only.

Texts are analysed in this process; the output carries only lengths, digests,
booleans and topic words (no raw message text, no secrets). No writes.
"""
import datetime
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

APP = "/var/www/admin_bot"
CHATS = [5885953495, -1002661910336]
OUT = {}

VAGUE = re.compile(
    r"\b(а что|что с|как там|а по|и что|ну и|посмотри|глянь|проверь|"
    r"последн|это|там|про него|про не[её]|об этом|выше)\b", re.IGNORECASE)

STOP = {"который", "которая", "которые", "почему", "потому", "сегодня",
        "вчера", "завтра", "можно", "нужно", "скажи", "расскажи", "давай",
        "сейчас", "просто", "вообще", "конечно", "дальше", "короче",
        "слушай", "смотри", "проверь", "посмот", "этого", "этому", "такой",
        "такие", "будет", "было", "были", "есть", "меня", "тебя", "него",
        "неё", "мочь", "хочу", "хочешь", "делать", "сделать"}


def utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def load_env():
    for line in open(APP + "/.env", encoding="utf-8", errors="replace"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def http_get(path, uid, *, chat=None):
    import config.settings as cfgmod
    base = "http://127.0.0.1:%d" % int(os.getenv("WEB_PORT", "8000"))
    fields = {"auth_date": str(int(time.time())), "query_id": "AAHturn28",
              "user": json.dumps({"id": int(uid), "first_name": "probe",
                                  "username": "probe"},
                                 separators=(",", ":"), sort_keys=True)}
    dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
    secret = hmac.new(b"WebAppData", cfgmod.settings.API_TOKEN.encode(),
                      hashlib.sha256).digest()
    digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    qs = urllib.parse.urlencode(dict(fields, hash=digest))
    headers = {"X-Telegram-Init-Data": qs}
    if chat is not None:
        headers["X-Chat-Id"] = str(chat)
    req = urllib.request.Request(base + path, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:
        return None, json.dumps({"client_error": type(exc).__name__}).encode()


def words(text):
    return [w for w in re.findall(r"[a-zа-яё]{4,}", (text or "").lower())]


def topics(text):
    return {w for w in words(text) if w not in STOP}


def skeleton(value, depth=0):
    """Key/type skeleton, scalar previews only for short non-text values."""
    if depth > 2:
        return "..."
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:20]:
            if k in ("text", "reply_parent", "own_output_text"):
                out[k] = "TEXT"
            elif isinstance(v, (dict, list)):
                out[k] = skeleton(v, depth + 1)
            elif isinstance(v, str):
                out[k] = v[:40]
            else:
                out[k] = v
        return out
    if isinstance(value, list):
        return [skeleton(v, depth + 1) for v in value[:3]]
    return value


def main():
    os.chdir(APP)
    import config.settings as cfgmod
    load_env()
    admin = int(cfgmod.settings.ADMIN_USER_ID)
    OUT["captured_utc"] = utc()
    per_chat = {}
    for chat_id in CHATS:
        entry = {"http": None, "available": None, "turns": []}
        for turn in (1, 2, 3):
            st, body = http_get(
                "/api/direct/turn-diagnostics?chat_id=%d&turn=%d&include_text=1"
                % (chat_id, turn), admin, chat=chat_id)
            entry["http"] = st
            if st != 200:
                entry["body_head"] = body[:200].decode("utf-8", "replace")
                break
            data = json.loads(body)
            entry["available"] = data.get("available")
            entry["reason"] = data.get("reason")
            turns = data.get("turns") or []
            if len(turns) < turn:
                break
            view = turns[turn - 1]
            if turn == 1:
                entry["skeleton"] = skeleton(view)
            src = (view.get("source") or {}) if isinstance(view, dict) else {}
            user_text = str(src.get("text") or "")
            sel = view.get("selection") or {}
            outputs = sel.get("self_outputs") if isinstance(sel, dict) else None
            bot_texts = [str(o.get("text") or "") for o in (outputs or [])
                         if isinstance(o, dict)]
            bot_text = " ".join(t for t in bot_texts if t)
            info = {
                "turn_index": turn,
                "ts": view.get("ts"),
                "stages": {k: bool(v) for k, v in
                           (view.get("stages") or {}).items()},
                "user_chars": len(user_text),
                "user_sha12": hashlib.sha256(
                    user_text.encode()).hexdigest()[:12] if user_text else None,
                "user_vague_followup": bool(VAGUE.search(user_text))
                if user_text else None,
                "user_topics": sorted(topics(user_text))[:8],
                "bot_turns": len(bot_texts),
                "bot_chars": len(bot_text),
                "bot_sha12": hashlib.sha256(
                    bot_text.encode()).hexdigest()[:12] if bot_text else None,
                "bot_topics": sorted(topics(bot_text))[:12],
                "context_keys": sorted((view.get("context") or {}).keys())
                if isinstance(view.get("context"), dict) else None,
                "selection_keys": sorted(sel.keys())
                if isinstance(sel, dict) else None,
                "retrieval_calls": len(view.get("retrieval") or []),
                "tools_present": bool(view.get("tools")),
                "search_present": bool(view.get("search")),
            }
            if user_text and bot_text:
                u, b = topics(user_text), topics(bot_text)
                info["bot_topics_absent_in_user"] = sorted(b - u)[:8]
                info["overlap_count"] = len(u & b)
            entry["turns"].append(info)
        per_chat[str(chat_id)] = entry
    OUT["chats"] = per_chat
    print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
