"""Post-run hygiene/regression check (read-only) after the golden run."""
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

ROOT = "/var/www/admin_bot"
SUBJECT = "prompts.checkup_system_prompt"


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    from config.settings import settings

    out = {}
    leftovers = subprocess.run(
        ["bash", "-lc", "ls -d /tmp/self_diag_golden_* 2>/dev/null | wc -l"],
        capture_output=True, text=True, timeout=20).stdout.strip()
    out["tmp_golden_dirs_left"] = leftovers
    du = subprocess.run(["du", "-sh", ".pytest_cache"], cwd=ROOT,
                        capture_output=True, text=True, timeout=20).stdout
    out["pytest_cache"] = du.strip()
    out["pycache_mtime"] = {
        name: time.strftime("%Y-%m-%dT%H:%M:%SZ",
                            time.gmtime(os.path.getmtime(
                                os.path.join(ROOT, name))))
        for name in (".pytest_cache", "tests/__pycache__")
        if os.path.exists(os.path.join(ROOT, name))
    }

    base = "http://127.0.0.1:%d" % int(os.getenv("WEB_PORT", "8000"))
    admin = int(os.environ["ADMIN_USER_ID"])

    def init_data(uid):
        fields = {"auth_date": str(int(time.time())), "query_id": "AAHpost",
                  "user": json.dumps({"id": int(uid), "first_name": "probe",
                                      "username": "probe"},
                                     separators=(",", ":"), sort_keys=True)}
        dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
        secret = hmac.new(b"WebAppData", settings.API_TOKEN.encode(),
                          hashlib.sha256).digest()
        digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        return urllib.parse.urlencode(dict(fields, hash=digest))

    req = urllib.request.Request(
        base + "/api/prompts/%s/versions" % SUBJECT,
        headers={"X-Telegram-Init-Data": init_data(admin)})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read())
        revs = data.get("revisions") or []
        times = sorted(str(r.get("created_at") or "") for r in revs)
        out["prompt"] = {
            "status": 200,
            "revisions_page": len(revs),
            "newest_revision_at": times[-1] if times else None,
            "active": {k: (data.get("active") or {}).get(k) for k in
                       ("revision_id", "sha256_12", "chars")},
            "effective_status": data.get("effective_status"),
        }
    except urllib.error.HTTPError as exc:
        out["prompt"] = {"status": exc.code}
    except Exception as exc:
        out["prompt"] = {"error": type(exc).__name__}

    health = subprocess.run(
        ["curl", "-s", "-m", "5", "-w", " %{http_code}",
         "http://127.0.0.1:8000/healthz"], capture_output=True, text=True,
        timeout=20).stdout.strip()
    out["healthz_local"] = health
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
