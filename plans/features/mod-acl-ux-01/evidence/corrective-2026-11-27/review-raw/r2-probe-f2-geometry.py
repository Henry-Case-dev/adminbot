import json, os, socket, sys, threading
ROOT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
e2e.PORT = port
httpd = e2e._start_server()
def handler(route, request):
    path = request.url.split("?")[0]
    if path.endswith("/api/config"):
        chat = bool(request.headers.get("x-chat-id"))
        payload = e2e.CONFIG_CHAT if chat else e2e.CONFIG_GLOBAL
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))
    return route.fulfill(status=200, content_type="application/json", body=json.dumps(e2e._stub_for(request.url)))
JS = r"""() => {
  const card = document.querySelector('article[data-mod="mod_experience"]');
  const btn = card.querySelector('[data-module-chat-tristate="on"]');
  const wrap = btn.closest('.module-tristate');
  const row = btn.closest('.module-control-row');
  const label = row.querySelector('.module-control-row__label');
  const state = card.querySelector('[data-module-state]');
  const foot = card.querySelector('[data-module-open]');
  const cards = Array.from(document.querySelectorAll('.module-catalog [data-mod]'));
  const idx = cards.indexOf(card); const next = cards[idx+1] || null;
  btn.scrollIntoView({block:'center'});
  const r = (el) => { if(!el) return null; const b=el.getBoundingClientRect(); return {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), left:+b.left.toFixed(1), right:+b.right.toFixed(1), h:+b.height.toFixed(1), w:+b.width.toFixed(1)}; };
  const b = btn.getBoundingClientRect();
  const cx = b.left + b.width/2, cy = b.top + b.height/2;
  const at = (x,y) => { const el=document.elementFromPoint(x,y); if(!el) return null; return {tag:el.tagName, tri:el.getAttribute('data-module-chat-tristate'), open:(el.getAttribute('data-module-open')!==null), cls:String(el.className||'').slice(0,45)}; };
  const fb = foot.getBoundingClientRect();
  const lb = label ? label.getBoundingClientRect() : null;
  const sb = state ? state.getBoundingClientRect() : null;
  return {
    vw: window.innerWidth, scrollW: document.documentElement.scrollWidth,
    card: r(card), btn: r(btn), wrap: r(wrap), wrapOverflow: getComputedStyle(wrap).overflow,
    after: (()=>{const a=getComputedStyle(btn,'::after'); return {h:a.height, top:a.top, bottom:a.bottom};})(),
    label: r(label), state: r(state), foot: r(foot), nextCard: r(next),
    hits: {
      m20: at(cx, cy-20), p20: at(cx, cy+20),
      label: lb ? at(lb.left+lb.width/2, lb.top+lb.height/2) : null,
      state: sb ? at(sb.left+sb.width/2, sb.top+sb.height/2) : null,
      footTopEdge: at(fb.left+fb.width/2, fb.top+2),
      footCenter: at(fb.left+fb.width/2, fb.top+fb.height/2),
      footTopLeft: at(fb.left+3, fb.top+2),
      footTopRight: at(fb.right-3, fb.top+2)
    }
  };
}"""
out = {}
with sync_playwright() as p:
    browser = p.chromium.launch()
    for (w,h) in [(390,844),(320,568),(1440,900)]:
        ctx = browser.new_context(viewport={"width":w,"height":h}, device_scale_factor=2, is_mobile=(w<768), has_touch=(w<768))
        ctx.add_init_script(e2e.TMA_STUB)
        ctx.route("**/api/**", handler)
        page = ctx.new_page()
        errs=[]; page.on("pageerror", lambda e: errs.append(str(e)[:150]))
        page.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
        page.wait_for_selector('article[data-mod="mod_experience"]', timeout=20000)
        page.wait_for_timeout(700)
        out[w] = page.evaluate(JS); out[w]["errors"] = errs
        ctx.close()
    browser.close()
httpd.shutdown()
print(json.dumps(out, ensure_ascii=False, indent=2))
