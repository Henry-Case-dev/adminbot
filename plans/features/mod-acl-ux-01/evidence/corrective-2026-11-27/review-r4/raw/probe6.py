import os, sys, json, threading
WT = sys.argv[1]
os.chdir(WT); sys.path.insert(0, WT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT,"tests","test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec); spec.loader.exec_module(m5c)
PROBE = r"""() => {
  const c = document.querySelector('article[data-mod="mod_experience"]');
  c.scrollIntoView({block:'center'});
  const st = c.querySelector('.module-state');
  const sv = c.querySelector('.module-state-value');
  const sb = st.getBoundingClientRect();
  const ob = c.querySelector('[data-module-open]').getBoundingClientRect();
  const fb = c.querySelector('.module-card-footer').getBoundingClientRect();
  const hit = (x,y) => { const e = document.elementFromPoint(x,y); if(!e) return null;
    const op = e.getAttribute && e.getAttribute('data-module-open');
    if (op !== null && op !== undefined) return 'OPEN';
    if (e.closest && e.closest('[data-module-open]')) return 'OPEN-closest';
    return e.tagName + '.' + String(e.className||'').slice(0,30); };
  const cx = sb.left + sb.width/2;
  return {cardH: +c.getBoundingClientRect().height.toFixed(1),
    state: {top:+sb.top.toFixed(1), bottom:+sb.bottom.toFixed(1), h:+sb.height.toFixed(1)},
    open: {top:+ob.top.toFixed(1), h:+ob.height.toFixed(1), left:+ob.left.toFixed(1)},
    footerTop: +fb.top.toFixed(1),
    hits: {top1: hit(cx, sb.top+1), top3: hit(cx, sb.top+3), center: hit(cx, (sb.top+sb.bottom)/2), bottom1: hit(cx, sb.bottom-1), below2: hit(cx, sb.bottom+2)},
    labelHit: (() => { const lb=c.querySelector('.module-control-row__label'); const r=lb.getBoundingClientRect(); return hit(r.left+r.width/2, r.top+r.height/2); })(),
    clickPt: {x: cx, y: (sb.top+sb.bottom)/2}};
}"""
port = m5c._free_port(); e2e.PORT = port
srv = e2e._start_server(); threading.Thread(target=srv.serve_forever, daemon=True).start()
out = {"worktree": WT}
for w,h,mob in [(390,844,True),(320,568,True)]:
    hh = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width":w,"height":h}, device_scale_factor=2, is_mobile=mob, has_touch=mob)
        ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", hh.handler)
        pg = ctx.new_page(); pg.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
        pg.wait_for_selector('article[data-mod="mod_experience"]'); pg.wait_for_timeout(500)
        r = pg.evaluate(PROBE)
        before = pg.url.split("#")[-1]
        pg.mouse.click(r["clickPt"]["x"], r["clickPt"]["y"]); pg.wait_for_timeout(900)
        r["click"] = {"before": before, "after": pg.url.split("#")[-1], "posts": [p0["url"] for p0 in hh.posts]}
        out[str(w)] = r
        ctx.close(); br.close()
srv.shutdown()
print(json.dumps(out, ensure_ascii=False, indent=1))
