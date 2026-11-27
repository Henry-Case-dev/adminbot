import os, sys, json, threading
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
os.chdir(WT); sys.path.insert(0, WT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT,"tests","test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec); spec.loader.exec_module(m5c)
port = m5c._free_port(); e2e.PORT = port
srv = e2e._start_server(); threading.Thread(target=srv.serve_forever, daemon=True).start()
out = {}
for w,h,mob,touch in [(768,1024,True,True),(1024,768,True,True),(1280,800,False,False)]:
    hh = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width":w,"height":h}, device_scale_factor=2 if mob else 1, is_mobile=mob, has_touch=touch)
        ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", hh.handler)
        pg = ctx.new_page(); errs=[]
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
        pg.wait_for_selector('article[data-mod="mod_experience"]'); pg.wait_for_timeout(500)
        out["%dx%d_m%s" % (w,h,mob)] = pg.evaluate("""() => { const cs=[...document.querySelectorAll('article.module-card')];
          const rows=new Set(cs.map(c=>Math.round(c.getBoundingClientRect().top)));
          return {vw: innerWidth, cols: cs.length ? document.querySelector('.module-catalog') ? [...document.querySelectorAll('article.module-card')].filter(c=>Math.abs(c.getBoundingClientRect().top - cs[0].getBoundingClientRect().top)<2).length : null : null,
            minH:+Math.min(...cs.map(c=>c.getBoundingClientRect().height)).toFixed(1), maxH:+Math.max(...cs.map(c=>c.getBoundingClientRect().height)).toFixed(1),
            btnH:+(cs[0].querySelector('.module-tristate-btn').getBoundingClientRect().height).toFixed(1),
            sw: document.documentElement.scrollWidth}; }""")
        out["%dx%d_m%s" % (w,h,mob)]["errors"] = errs
        ctx.close(); br.close()
srv.shutdown()
print(json.dumps(out, ensure_ascii=False))
