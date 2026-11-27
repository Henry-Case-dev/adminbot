import json, os, sys, threading
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
os.chdir(WT); sys.path.insert(0, WT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT, "tests", "test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec); spec.loader.exec_module(m5c)

JS = r"""() => {
  const card = document.querySelector('article[data-mod="mod_experience"]');
  const r = card.getBoundingClientRect();
  const pick = sel => { const e = card.querySelector(sel); if (!e) return null; const q = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return {top: +(q.top-r.top).toFixed(2), bottom: +(q.bottom-r.top).toFixed(2), h: +q.height.toFixed(2), w: +q.width.toFixed(2),
      fs: cs.fontSize, lh: cs.lineHeight, text: (e.innerText||'').slice(0,60)}; };
  const btn = card.querySelector('[data-module-chat-tristate="on"]');
  const br = btn.getBoundingClientRect();
  const label = card.querySelector('.module-control-row__label');
  const lr = label.getBoundingClientRect();
  const state = card.querySelector('.module-state');
  const sr = state.getBoundingClientRect();
  const tristate = card.querySelector('.module-tristate');
  const tr = tristate.getBoundingClientRect();
  const footer = card.querySelector('.module-card-footer');
  const fr = footer.getBoundingClientRect();
  const phrase = card.querySelector('.module-card-phrase');
  const pr = phrase.getBoundingClientRect();
  const openBtn = card.querySelector('[data-module-open]');
  return {cardH: +r.height.toFixed(2), cardW: +r.width.toFixed(2),
    title: pick('.module-title'), phrase: pick('.module-card-phrase'), label: pick('.module-control-row__label'),
    state: pick('.module-state-value'), footer: pick('.module-card-footer'), open: pick('[data-module-open]'),
    btn: {h: +br.height.toFixed(2), w: +br.width.toFixed(2), top: +(br.top-r.top).toFixed(2), bottom: +(br.bottom-r.top).toFixed(2)},
    tristate: {h: +tr.height.toFixed(2), top: +(tr.top-r.top).toFixed(2), bottom: +(tr.bottom-r.top).toFixed(2)},
    footerTop: +(fr.top-r.top).toFixed(2),
    gaps: {titleToPhrase: +(pr.top - card.querySelector('.module-title').getBoundingClientRect().bottom).toFixed(2),
           phraseToControl: +(lr.top - pr.bottom).toFixed(2),
           labelToPill: +(br.top - lr.bottom).toFixed(2),
           pillToState: +(sr.top - br.bottom).toFixed(2),
           stateToFooter: +(fr.top - sr.bottom).toFixed(2)},
    overlaps: {phraseLabel: pr.bottom > lr.top + 0.01, pillLabel: br.top < lr.bottom - 0.01, pillState: sr.top < br.bottom - 0.01}};
}"""
res = {}
port = m5c._free_port(); e2e.PORT = port
httpd = e2e._start_server(); threading.Thread(target=httpd.serve_forever, daemon=True).start()
for w, h, mob in [(390,844,True),(320,568,True),(1440,900,False)]:
    hh = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if mob else 1, is_mobile=mob, has_touch=mob)
        ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", hh.handler)
        pg = ctx.new_page(); pg.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
        pg.wait_for_selector('article[data-mod="mod_experience"]'); pg.wait_for_timeout(600)
        res[str(w)] = pg.evaluate(JS)
        pg.locator('article[data-mod="mod_experience"]').screenshot(path=r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\shots\card-%d.png" % w)
        ctx.close(); br.close()
httpd.shutdown()
json.dump(res, open(r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\raw\layout.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
