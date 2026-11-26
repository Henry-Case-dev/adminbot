"""Build an instrumented copy of the M4A catalog e2e tool (read-only triage).

The only changes are:
  * REPO comes from PROBE_REPO instead of the tool's own location;
  * every routed request is appended to REQ_LOG (time, method, url,
    x-chat-id, page url);
  * REQ_LOG is written to PROBE_LOG at the end of main().

No product or repo test code is modified; this artifact lives in the
triage evidence directory.
"""
import os
import sys

SRC = sys.argv[1]
DST = sys.argv[2]
tool_path = os.path.join(SRC, "tools", "ui_mod_acl_m4_catalog_e2e.py")
text = open(tool_path, encoding="utf-8").read()

old_repo = 'REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))'
assert old_repo in text
text = text.replace(
    old_repo,
    'REPO = os.environ["PROBE_REPO"]\nREQ_LOG = []',
    1)

old_route = """    def _route(route):
        req = route.request
        url = req.url.split("?")[0]"""
new_route = """    def _route(route):
        req = route.request
        try:
            REQ_LOG.append({
                "t": round((time.time() - T0) * 1000),
                "method": req.method,
                "url": req.url,
                "chat": (req.headers or {}).get("x-chat-id"),
                "page": (req.frame.url if req.frame else ""),
            })
        except Exception:  # noqa: BLE001
            pass
        url = req.url.split("?")[0]"""
assert old_route in text
text = text.replace(old_route, new_route, 1)

old_main = "def main() -> int:\n    from playwright.sync_api import sync_playwright"
new_main = ("def main() -> int:\n    global T0\n    from playwright.sync_api import sync_playwright\n"
            "    T0 = time.time()")
assert old_main in text
text = text.replace(old_main, new_main, 1)

old_import = "import copy\nimport json\nimport os\nimport sys\nimport threading"
new_import = "import copy\nimport json\nimport os\nimport sys\nimport threading\nimport time"
assert old_import in text
text = text.replace(old_import, new_import, 1)

old_tail = '    print("M4A-CATALOG-E2E " + ("FAIL" if failures else "OK")'
new_tail = ('    log_path = os.environ.get("PROBE_LOG")\n'
            '    if log_path:\n'
            '        with open(log_path, "w", encoding="utf-8") as fh:\n'
            '            json.dump(REQ_LOG, fh, ensure_ascii=False, indent=1)\n'
            + old_tail)
assert old_tail in text
text = text.replace(old_tail, new_tail, 1)

open(DST, "w", encoding="utf-8").write(text)
print("wrote", DST, len(text))
