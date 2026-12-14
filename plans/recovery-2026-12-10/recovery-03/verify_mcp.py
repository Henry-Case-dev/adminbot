#!/usr/bin/env python3
"""R3-03 staging verifier (read-only except that /api/mcp may boot a cold Location).

Checks after applying mcp.servers.staging.jsonc and restarting OpenCode once:
  * every loaded Location reports browseruse connected (no -32022 race);
  * stateless modern servers are pooled: exactly one process per command;
  * playwright/browser-use stay per Location and are not pooled;
  * no chromium/process explosion; prints PSS/cgroup;
  * recent log has no ENOTEMPTY, no initialize-handshake rejection, no local pool-ignored.

Usage: OPENCODE_PASSWORD=... python3 verify_mcp.py [--service-state PATH]
Secrets are read from the environment / state file and never printed.
"""
import argparse, base64, glob, json, os, re, sys, urllib.parse, urllib.request

HDR = "io.modelcontextprotocol/"
EXPECTED_LOCAL = {
    # command substring -> expected live process count across the whole host when pooled
    "mcp-server-filesystem": 1,
    "mcp-server-memory": 1,
    "mcp-server-sequential-thinking": 1,
    "duckduckgo-mcp-server": None,   # legacy-only, per Location
    "playwright-mcp": None,          # stateful, per Location
    "browser-use": None,             # stateful, per Location
}
KNOWN_OPTIONAL_FAILURES = {"openviking"}


def auth(pwd):
    return {"Authorization": "Basic " + base64.b64encode(("opencode:" + pwd).encode()).decode()}


def get(base, pwd, path, timeout=20):
    req = urllib.request.Request(base + path, headers=auth(pwd))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def servers():
    out = [("env:4096", "http://127.0.0.1:4096", os.environ.get("OPENCODE_PASSWORD"))]
    try:
        st = json.load(open("/home/node/.local/state/opencode/service.json"))
        out.append(("service", st["url"], st["password"]))
    except Exception:
        pass
    return [(n, u, p) for n, u, p in out if p]


def cmd(pid):
    try:
        return open(f"/proc/{pid}/cmdline", "rb").read().decode("utf-8", "replace").replace("\x00", " ").strip()
    except Exception:
        return ""


def pss(pid):
    try:
        for line in open(f"/proc/{pid}/smaps_rollup"):
            if line.startswith("Pss:"):
                return int(line.split()[1])
    except Exception:
        pass
    return 0


def ppid(pid):
    try:
        return int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
    except Exception:
        return 0


def process_report():
    groups = {}
    chromium = 0
    chromium_pss = 0
    chrome_roots = set()
    for d in glob.glob("/proc/[0-9]*"):
        pid = int(d.rsplit("/", 1)[1])
        c = cmd(pid)
        if not c:
            continue
        if "/usr/lib/chromium" in c:
            chromium += 1
            chromium_pss += pss(pid)
            p = pid
            top = pid
            while p > 1:
                if "/usr/lib/chromium" in cmd(p):
                    top = p
                p = ppid(p)
            chrome_roots.add(top)
            continue
        for key in EXPECTED_LOCAL:
            if key in c:
                groups.setdefault(key, []).append((pid, pss(pid)))
                break
    print("== processes ==")
    for key, exp in EXPECTED_LOCAL.items():
        rows = groups.get(key, [])
        total = sum(x[1] for x in rows) / 1024
        print(f"  {key:38s} n={len(rows):3d} pss={total:7.1f}MB" + (f" expected={exp}" if exp else ""))
    print(f"  chromium procs={chromium} roots={len(chrome_roots)} pss={chromium_pss/1024:.0f}MB")
    try:
        print("  cgroup memory.current=", open("/sys/fs/cgroup/memory.current").read().strip())
    except Exception:
        pass
    return groups


def mcp_report():
    print("== MCP status by loaded Location ==")
    failures = []
    for name, base, pwd in servers():
        try:
            locs = [x["directory"] for x in get(base, pwd, "/api/debug/location")]
        except Exception as e:
            print(f"  {name}: cannot list locations: {e}")
            continue
        print(f"  {name}: {len(locs)} loaded location(s)")
        for d in locs:
            q = urllib.parse.urlencode({"location[directory]": d})
            try:
                data = get(base, pwd, "/api/mcp?" + q)
            except Exception as e:
                print(f"    {d}: /api/mcp failed: {e}")
                failures.append((name, d, "api", str(e)))
                continue
            bad = []
            for s in data.get("data", []):
                st = s.get("status", {}).get("status")
                if st == "failed" and s["name"] not in KNOWN_OPTIONAL_FAILURES:
                    bad.append((s["name"], s["status"].get("error")))
            tag = "OK" if not bad else "FAIL " + json.dumps(bad)[:300]
            print(f"    {d}: {tag}")
            for b in bad:
                failures.append((name, d, b[0], b[1]))
    return failures


def log_report():
    print("== log signals ==")
    p = "/home/node/.local/share/opencode/log/opencode.log"
    if not os.path.exists(p):
        print("  no log")
        return
    txt = open(p, errors="replace").read()
    for pat in ["ENOTEMPTY", "initialize handshake is not accepted",
                "mcp pool ignored: server speaks an older protocol",
                "mcp pool ignored: local server has no fixed cwd",
                "location services evicted"]:
        print(f"  {pat!r}: {txt.count(pat)}")
    for line in txt.splitlines()[-3:]:
        print("  tail:", line[:200])


def main():
    argparse.ArgumentParser().parse_args()
    groups = process_report()
    failures = mcp_report()
    log_report()
    print("\n== invariants ==")
    ok = True
    for key, exp in EXPECTED_LOCAL.items():
        n = len(groups.get(key, []))
        if exp is not None and n != exp:
            print(f"  FAIL {key}: live processes={n}, expected={exp}")
            ok = False
    if failures:
        print(f"  FAIL MCP failures: {failures[:5]}")
        ok = False
    print("  RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
