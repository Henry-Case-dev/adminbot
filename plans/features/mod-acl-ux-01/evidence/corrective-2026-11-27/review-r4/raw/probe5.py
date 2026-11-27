import os, sys, json, threading
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
os.chdir(WT); sys.path.insert(0, WT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT,"tests","test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec); spec.loader.exec_module(m5c)
PROBE = r"""() => {
  const c = document.querySelector('article[data-mod="mod_experience"]');
  const st = c.querySelector('.module-state');
  const stv = c.querySelector('.module-state-value');
  const openBtn = c.querySelector('[data-module-open]');
  const sb = st.getBoundingClientRect();
  const ob = openBtn.getBoundingClientRect();
  const fb = c.querySelector('.module-card-footer').getBoundingClientRect();
  const hit = (x, y) => { const e = document.elementFromPoint(x, y); if (!e) return null;
    const op = e.getAttribute && e.getAttribute('data-module-open');
    if (op !== null && op !== undefined) return 'OPEN';
    if (e.closest && e.closest('[data-module-open]')) return 'OPEN-closest';
    return e.tagName + '.' + String(e.className||'').slice(0,32); };
  const cx = sb.left + sb.width/2;
  const res = {stateRect: {top: +sb.top.toFixed(1), bottom: +sb.bottom.toFixed(1), h: +sb.height.toFixed(1)},
    openRect: {top: +ob.top.toFixed(1), bottom: +ob.bottom.toFixed(1), h: +ob.height.toFixed(1), x: +ob.left.toFixed(1)},
    footerTop: +fb.top.toFixed(1),
    stateHits: {top: hit(cx, sb.top+1), center: hit(cx, (sb.top+sb.bottom)/2), bottom: hit(cx, sb.bottom-1),
                leftThird: hit(sb.left + sb.width*0.2, sb.top+2)},
    stateTitle: st.getAttribute('title')};
  return res;
}"""
port = m5c._free_port(); e2e.PORT = port
srv = e2e._start_server(); threading.Thread(target=srv.serve_forever, daemon=True).start()
out = {}
for w,h,mob in [(390,844,True),(320,568,True),(1440,900,False)]:
    hh = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width":w,"height":h}, device_scale_factor=2 if mob else 1, is_mobile=mob, has_touch=mob)
        ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", hh.handler)
        pg = ctx.new_page(); errs=[]
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
        pg.wait_for_selector('article[data-mod="mod_experience"]'); pg.wait_for_timeout(500)
        r = pg.evaluate(PROBE)
        # click at state center and observe navigation
        box = pg.evaluate("() => { const c=document.querySelector('article[data-mod=mod_experience]'); c.scrollIntoView({block:'center'}); const st=c.querySelector('.module-state').getBoundingClientRect(); return {x: st.left+st.width/2, y: st.top+st.height/2}; }")
        pg.wait_for_timeout(200)
        before = pg.url
        pg.mouse.click(box["x"], box["y"])
        pg.wait_for_timeout(800)
        r["clickStateCenter"] = {"before": before.split("#")[-1], "after": pg.url.split("#")[-1]}
        r["errors"] = errs
        out[str(w)] = r
        ctx.close(); br.close()
srv.shutdown()
json.dump(out, open(r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\raw\hit-overlap.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
