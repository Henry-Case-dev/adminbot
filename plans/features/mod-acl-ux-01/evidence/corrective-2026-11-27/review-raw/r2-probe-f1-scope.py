import json, os, socket, sys
ROOT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
sys.path.insert(0, ROOT); os.chdir(ROOT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
A = e2e.CHAT_ID; B = e2e.CHAT_ID2
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
e2e.PORT = port
httpd = e2e._start_server()
calls = {"pipeline": [], "lessons": []}
def chat_of(request):
    h = request.headers.get("x-chat-id")
    if h: return str(h)
    q = request.url.split("?")[1] if "?" in request.url else ""
    for part in q.split("&"):
        if part.startswith("chat_id="): return part.split("=",1)[1]
    return None
def lessons(count):
    row = {"lesson_id":"L1","version":1,"created_at":1795760000,"type":"failure_pattern","status":"active","scope":"chat","scope_chat_id":A}
    return {"enabled":True,"state":"implemented" if count else "not_run","count":count,"lessons":[row] if count else []}
TOT = {str(A): {"active":1,"suspended":464,"superseded":79}, str(B): {"active":2,"suspended":5,"superseded":0}, None: {"active":1,"suspended":600,"superseded":10}}
CNT = {str(A): 100, str(B): 3, None: 0}
def handler(route, request):
    path = request.url.split("?")[0]
    c = chat_of(request)
    if path.endswith("/api/config"):
        payload = e2e.CONFIG_CHAT if c else e2e.CONFIG_GLOBAL
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))
    if path.endswith("/api/experience/pipeline"):
        calls["pipeline"].append(c)
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"counters":{"lessons":TOT.get(c, TOT[None])},"learning_analytics":{"lessons":{"total":sum(TOT.get(c, TOT[None]).values())}}}))
    if path.endswith("/api/memory/lessons"):
        calls["lessons"].append(c)
        n = CNT.get(c, CNT[None])
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(lessons(n)))
    return route.fulfill(status=200, content_type="application/json", body=json.dumps(e2e._stub_for(request.url)))
def read(page):
    return page.evaluate("""() => {
      const q=s=>document.querySelector(s); const t=s=>{const e=q(s);return e?e.innerText.replace(/\\s+/g,' ').trim():null};
      return {count: t('[data-overview-history-count]'), now: t('[data-overview-history-now]'), scope: t('.scope-trigger')};
    }""")
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width":1440,"height":900})
    ctx.add_init_script(e2e.TMA_STUB)
    ctx.route("**/api/**", handler)
    page = ctx.new_page(); errs=[]; page.on("pageerror", lambda e: errs.append(str(e)[:120]))
    page.goto("http://127.0.0.1:%d/web/index.html#/modules/experience" % port, wait_until="load")
    page.wait_for_selector('[data-overview-history-count]', timeout=20000)
    page.wait_for_timeout(1500)
    out = {"after_enter_A": read(page), "calls_after_A": dict(calls)}
    page.evaluate("(id) => window.__adminbotVm.setActiveChat(id)", B)
    page.wait_for_timeout(2500)
    out["after_switch_B"] = read(page); out["calls_after_B"] = dict(calls)
    page.evaluate("() => window.__adminbotVm.setActiveChat(null)")
    page.wait_for_timeout(2500)
    out["after_switch_global"] = read(page); out["calls_after_global"] = dict(calls)
    out["errors"] = errs
    ctx.close(); browser.close()
httpd.shutdown()
print(json.dumps(out, ensure_ascii=False, indent=2))
