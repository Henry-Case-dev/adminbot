"""SELF-DIAG-01 postdeploy-3 probe #2 (read-only, loopback).

Answers exactly what probe #1 left open:
  * AC-11 key-level diff between roles in the global scope (secret vs prompt
    text vs unexplained) and the chat scope;
  * GRAL-04 effective state of flags.checkup_enabled and the module-registry
    entry for the checkup capability;
  * full self-diagnosis payload and the diagnostic-policy payload (base64) for
    the local UI render and the secret/source checks;
  * prompt-history facts (D6-03) and the denial legs.
Texts of prompts and secret values are never printed; payloads are the product
snapshots the UI itself receives.
"""
import base64
import datetime
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.getenv("SD3_ROOT", "/var/www/admin_bot")
SUBJECT = "prompts.checkup_system_prompt"
PROMPT_CATEGORIES = {"prompts", "character", "style"}


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    from config.settings import settings

    web_port = int(os.getenv("WEB_PORT", "8000"))
    base = "http://127.0.0.1:%d" % web_port

    def init_data(uid):
        fields = {"auth_date": str(int(time.time())), "query_id": "AAHprobe2",
                  "user": json.dumps({"id": int(uid), "first_name": "probe",
                                      "username": "probe"},
                                     separators=(",", ":"), sort_keys=True)}
        dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
        secret = hmac.new(b"WebAppData", settings.API_TOKEN.encode(),
                          hashlib.sha256).digest()
        digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        return urllib.parse.urlencode(dict(fields, hash=digest))

    def call(path, uid, *, chat=None):
        headers = {"X-Telegram-Init-Data": init_data(uid)}
        if chat is not None:
            headers["X-Chat-Id"] = str(chat)
        req = urllib.request.Request(base + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=240) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except Exception as exc:
            return None, json.dumps({"client_error": type(exc).__name__}
                                    ).encode()

    admin = int(os.environ["ADMIN_USER_ID"])
    moderator = 134812796
    user = int(os.getenv("ALAN_USER_ID") or 999000001)
    chat = -1002661910336

    out = {"captured_utc": datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

    def keydiff(a_items, b_items):
        a = {str(i.get("key")): i for i in a_items}
        b = {str(i.get("key")): i for i in b_items}
        withheld = sorted(set(a) - set(b))
        buckets = {"secret": [], "prompt_text": [], "other": []}
        for k in withheld:
            item = a[k]
            if item.get("secret"):
                buckets["secret"].append(k)
            elif str(item.get("category") or "") in PROMPT_CATEGORIES:
                buckets["prompt_text"].append(k)
            else:
                buckets["other"].append(k)
        return {
            "items_admin": len(a), "items_other": len(b),
            "withheld_total": len(withheld),
            "withheld_secret": len(buckets["secret"]),
            "withheld_prompt_text": len(buckets["prompt_text"]),
            "withheld_unexplained": buckets["other"],
            "withheld_prompt_keys": buckets["prompt_text"],
            "extra_keys": sorted(set(b) - set(a)),
        }

    configs = {}
    for name, uid in (("admin", admin), ("moderator", moderator),
                      ("user", user)):
        status, body = call("/api/config", uid)
        entry = {"status": status, "bytes": len(body)}
        if status == 200:
            data = json.loads(body)
            entry["items"] = len(data.get("items") or [])
            entry["_items"] = data.get("items") or []
            entry["modules_type"] = type(data.get("modules")).__name__
            entry["_modules"] = data.get("modules")
            configs[name] = entry
        else:
            configs[name] = entry
    out["config"] = {
        "global_user_vs_admin": keydiff(configs["admin"]["_items"],
                                        configs["user"]["_items"])
        if configs.get("admin", {}).get("_items") is not None
        and configs.get("user", {}).get("_items") is not None else None,
        "global_moderator_vs_admin": keydiff(
            configs["admin"]["_items"], configs["moderator"]["_items"])
        if configs.get("admin", {}).get("_items") is not None
        and configs.get("moderator", {}).get("_items") is not None else None,
        "bytes": {k: v["bytes"] for k, v in configs.items()},
        "items": {k: v.get("items") for k, v in configs.items()},
    }
    # flags.checkup_enabled effective state (GRAL-04)
    flag = None
    for item in (configs.get("admin", {}).get("_items") or []):
        if item.get("key") == "flags.checkup_enabled":
            flag = {k: item.get(k) for k in
                    ("value", "source", "updated_at", "view_roles",
                     "edit_roles", "category", "group", "effective_value")}
    out["checkup_flag"] = flag
    # module entry
    mods = configs.get("admin", {}).get("_modules")
    mod_entry = None
    if isinstance(mods, list):
        for mod in mods:
            ident = str(mod.get("id") or mod.get("capability") or "")
            key = str(mod.get("key") or "")
            if ident == "checkup" or key == "flags.checkup_enabled":
                mod_entry = mod
    elif isinstance(mods, dict):
        mod_entry = mods.get("checkup")
    out["checkup_module"] = mod_entry
    out["modules_count"] = (len(mods) if isinstance(mods, list)
                            else len(mods or {}))

    # chat-scope configs (counts only)
    chat_cfg = {}
    for name, uid in (("moderator", moderator), ("user", user),
                      ("admin", admin)):
        status, body = call("/api/config", uid, chat=chat)
        entry = {"status": status, "bytes": len(body)}
        if status == 200:
            data = json.loads(body)
            items = data.get("items") or []
            entry["items"] = len(items)
            entry["prompts_keys"] = sum(
                1 for i in items
                if str(i.get("key") or "").startswith("prompts."))
            entry["prompt_text_items"] = sum(
                1 for i in items
                if str(i.get("category") or "") in PROMPT_CATEGORIES)
            entry["subject_present"] = any(
                i.get("key") == SUBJECT for i in items)
        else:
            try:
                entry["detail"] = json.loads(body).get("detail")
            except Exception:
                entry["detail"] = None
        chat_cfg[name] = entry
    out["config_chat"] = chat_cfg

    # full payloads (base64)
    status, body = call("/api/status/self-diagnosis", admin)
    out["selfdiag_status"] = status
    out["selfdiag_bytes"] = len(body)
    out["selfdiag_b64"] = base64.b64encode(body).decode("ascii")
    status, body = call("/api/status", admin)
    out["status_status"] = status
    out["status_b64"] = base64.b64encode(body).decode("ascii")
    status, body = call("/api/access/diagnostic_policy", admin)
    out["policy_status"] = status
    out["policy_b64"] = base64.b64encode(body).decode("ascii")
    status, body = call(
        "/api/access/diagnostic_policy/explain?telegram_id=%d"
        "&capability=bot_server_state" % admin, admin)
    out["explain_status"] = status
    out["explain_b64"] = base64.b64encode(body).decode("ascii")

    # prompt history (D6-03)
    status, body = call("/api/prompts/%s/versions" % SUBJECT, admin)
    prompt = {"status": status}
    if status == 200:
        data = json.loads(body)
        revs = data.get("revisions") or []
        times = sorted(str(r.get("created_at") or "") for r in revs)
        prompt.update({
            "revisions_page": len(revs),
            "activations_page": len(data.get("activations") or []),
            "newest_revision_at": times[-1] if times else None,
            "active": {k: (data.get("active") or {}).get(k) for k in
                       ("revision_id", "origin", "sha256_12", "chars",
                        "created_at")},
            "effective_origin": data.get("effective_origin"),
            "effective_status": data.get("effective_status"),
            "journal_available": data.get("journal_available"),
        })
    out["prompt"] = prompt
    # denial legs
    legs = {}
    for name, uid in (("admin", admin), ("moderator", moderator)):
        st, bd = call("/api/prompts/%s/versions" % SUBJECT, uid)
        legs["prompt_versions_" + name] = st
        st2, bd2 = call("/api/speech/block/factcheck.base.single", uid)
        legs["speech_block_" + name] = st2
        st3, bd3 = call("/api/access/diagnostic_policy", uid)
        legs["policy_" + name] = st3
    out["denial_legs"] = legs
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
