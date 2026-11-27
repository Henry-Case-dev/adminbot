import json, socket, sys, threading, os
ROOT = sys.argv[1]
WIDTH = int(sys.argv[2]); HEIGHT = int(sys.argv[3]); MOBILE = sys.argv[4] == "1"
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from playwright.sync_api import sync_playwright
import tools.ui_mod_acl_m4_catalog_e2e as e2e

sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
e2e.PORT = port
httpd = e2e._start_server(); threading.Thread(target=httpd.serve_forever, daemon=True).start()

def handler(route, request):
    url = request.url; path = url.split("?")[0]
    if request.method == "POST":
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"saved": [], "updated_at": "ts"}))
    if path.endswith("/api/config"):
        chat = bool(request.headers.get("x-chat-id"))
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps(e2e.CONFIG_CHAT if chat else e2e.CONFIG_GLOBAL))
    if path.endswith("/api/memory/lessons"):
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps({"enabled": True, "state": "implemented", "count": 3, "lessons": []}))
    if path.endswith("/api/experience/pipeline"):
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps({"enabled": True, "state": "working", "counters": {"lessons": {"active": 1}}}))
    return route.fulfill(status=200, content_type="application/json", body=json.dumps(e2e._stub_for(url)))

JS = r"""() => {
  const card = document.querySelector('article[data-mod="mod_experience"]');
  if (!card) return {missing:'card'};
  const btn = card.querySelector('[data-module-chat-tristate="on"]');
  const cs = getComputedStyle(card);
  const ts = getComputedStyle(card.querySelector('.module-tristate'));
  const b = btn ? btn.getBoundingClientRect() : null;
  const h1 = card.querySelector('.module-card-title, .module-card h3, h3');
  return {
    cardH: Math.round(card.getBoundingClientRect().height*100)/100,
    cardPad: cs.padding, cardGap: cs.gap,
    tristateH: Math.round(card.querySelector('.module-tristate').getBoundingClientRect().height*100)/100,
    tristateCssMinH: ts.minHeight, tristatePos: ts.position,
    btnH: b? Math.round(b.height*100)/100 : null,
    titleLines: h1? Math.round(h1.getBoundingClientRect().height) : null,
    docScrollW: document.documentElement.scrollWidth, winW: window.innerWidth,
    cards: Array.from(document.querySelectorAll('article.module-card')).slice(0,6).map(c => Math.round(c.getBoundingClientRect().height))
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":WIDTH,"height":HEIGHT}, device_scale_factor=2 if MOBILE else 1,
                        is_mobile=MOBILE, has_touch=MOBILE)
    ctx.add_init_script(e2e.TMA_STUB)
    ctx.route("**/api/**", handler)
    page = ctx.new_page()
    errs=[]; page.on("pageerror", lambda e: errs.append(str(e)[:160]))
    page.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
    page.wait_for_selector('article[data-mod="mod_experience"]', timeout=20000)
    page.wait_for_timeout(600)
    out = page.evaluate(JS)
    out["errors"]=errs
    print(json.dumps(out, ensure_ascii=False))
    ctx.close(); b.close()
httpd.shutdown()
