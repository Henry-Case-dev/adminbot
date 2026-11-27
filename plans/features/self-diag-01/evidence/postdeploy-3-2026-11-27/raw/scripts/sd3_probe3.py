"""SELF-DIAG-01 postdeploy-3 probe #3 (read-only): chat-layer prompt override,
journal health since the deploy, and the paired uptime sample.
"""
import datetime
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.getenv("SD3_ROOT", "/var/www/admin_bot")
SUBJECT = "prompts.checkup_system_prompt"
CHAT = -1002661910336


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    from config.settings import settings

    base = "http://127.0.0.1:%d" % int(os.getenv("WEB_PORT", "8000"))

    def init_data(uid):
        fields = {"auth_date": str(int(time.time())), "query_id": "AAHprobe3",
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
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=240) as resp:
                return resp.status, resp.read(), round(time.time() - t0, 2)
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), round(time.time() - t0, 2)
        except Exception as exc:
            return None, json.dumps({"client_error": type(exc).__name__}
                                    ).encode(), None

    admin = int(os.environ["ADMIN_USER_ID"])
    out = {"captured_utc": datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

    # chat-layer override of the checkup prompt (D6-03 chat leg)
    status, body, elapsed = call("/api/config", admin, chat=CHAT)
    chat_leg = {"status": status, "seconds": elapsed}
    if status == 200:
        data = json.loads(body)
        item = next((i for i in (data.get("items") or [])
                     if i.get("key") == SUBJECT), None)
        if item is not None:
            value = str(item.get("value"))
            chat_leg.update({
                "subject_present": True,
                "chars": len(value),
                "sha12": hashlib.sha256(value.encode()).hexdigest()[:12],
                "chat_source": item.get("chat_source"),
                "source": item.get("source"),
                "updated_at": item.get("updated_at"),
                "chat_updated_at": item.get("chat_updated_at"),
                "global_value_chars": len(str(item.get("global_value"))),
                "global_value_sha12": hashlib.sha256(
                    str(item.get("global_value")).encode()).hexdigest()[:12],
            })
        else:
            chat_leg["subject_present"] = False
    out["chat_prompt"] = chat_leg

    # paired uptime sample (D6-12)
    t1 = time.time()
    s1, b1, e1 = call("/api/status", admin)
    t2 = time.time()
    sd, bd, e2 = call("/api/status/self-diagnosis", admin)
    t3 = time.time()
    s3, b3, e3 = call("/api/status", admin)
    pair = {"t1": round(t1, 3), "t2": round(t2, 3), "t3": round(t3, 3),
            "status1": s1, "selfdiag": sd, "status2": s3}
    if s1 == 200:
        pair["status1_uptime"] = (json.loads(b1).get("bot") or {}).get(
            "uptime_seconds")
        pair["status1_started"] = (json.loads(b1).get("bot") or {}).get(
            "started_at")
    if sd == 200:
        rt = json.loads(bd).get("runtime") or {}
        pair["selfdiag_uptime"] = rt.get("uptime_seconds")
        pair["selfdiag_started"] = rt.get("started_at")
        pair["selfdiag_uptime_type"] = type(rt.get("uptime_seconds")).__name__
    if s3 == 200:
        pair["status2_uptime"] = (json.loads(b3).get("bot") or {}).get(
            "uptime_seconds")
    out["uptime_pair"] = pair

    # journal since the deploy (read-only)
    journal = {}
    try:
        with open(os.path.join(ROOT, ".deploy/release.json"),
                  encoding="utf-8") as fh:
            deployed_at = json.load(fh).get("deployed_at") or ""
        since = deployed_at.replace("T", " ")[:19]
        raw = subprocess.run(
            ["journalctl", "-u", "admin_bot", "--since", since,
             "--no-pager", "-o", "cat"],
            capture_output=True, text=True, timeout=120).stdout
        lines = raw.splitlines()
        journal = {
            "since": since,
            "lines": len(lines),
            "error_lines": sum(1 for l in lines if " - ERROR - " in l),
            "critical_lines": sum(1 for l in lines if " - CRITICAL - " in l),
            "tracebacks": sum(1 for l in lines if "Traceback (most recent"),
            "http_5xx": sum(1 for l in lines if "status=5" in l),
            "prompt_text_denied_500": sum(
                1 for l in lines
                if "PromptTextDenied" in l and "status=500" in l),
            "scope_degraded": sum(1 for l in lines if "scope degraded" in l),
            "self_diag_mentions": sum(
                1 for l in lines
                if "self_diagnosis" in l or "self-diag" in l.lower()),
        }
        errors = [l[:160] for l in lines if " - ERROR - " in l][:5]
        journal["error_samples"] = errors
    except Exception as exc:
        journal["error"] = type(exc).__name__ + ": " + str(exc)[:120]
    out["journal"] = journal
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
