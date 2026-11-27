import json, os, sys, threading, traceback
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
os.chdir(WT); sys.path.insert(0, WT)
import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT, "tests", "test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec); spec.loader.exec_module(m5c)

DUMP = r"""() => {
  const cards = [...document.querySelectorAll('article.module-card')];
  const info = cards.map(c => {
    const r = c.getBoundingClientRect();
    const sv = c.querySelector('.module-state-value');
    const lbl = c.querySelector('.module-control-row__label');
    const trs = [...c.querySelectorAll('.module-card .module-tristate')];
    const kids = [...c.children].map(k => { const q = k.getBoundingClientRect(); return {cls: String(k.className||'').slice(0,26), top: +(q.top - r.top).toFixed(1), bottom: +(q.bottom - r.top).toFixed(1), h: +q.height.toFixed(1)}; });
    const btns = [...c.querySelectorAll('.module-tristate-btn')].map(b => +b.getBoundingClientRect().height.toFixed(1));
    return {id: c.getAttribute('data-mod'), w: +r.width.toFixed(1), h: +r.height.toFixed(1),
      state: sv ? sv.innerText : null, stateSW: sv ? sv.scrollWidth : null, stateCW: sv ? sv.clientWidth : null,
      lbl: lbl ? lbl.innerText : null, lblSW: lbl ? lbl.scrollWidth : null, lblCW: lbl ? lbl.clientWidth : null, lblH: lbl ? +lbl.getBoundingClientRect().height.toFixed(1) : null,
      tristateH: trs.map(t => +t.getBoundingClientRect().height.toFixed(1)), btnH: btns,
      kids: kids, cardH: +r.height.toFixed(1), scrollH: c.scrollHeight, clientH: c.clientHeight,
      overflowStyle: getComputedStyle(c).overflow};
  });
  return {vw: window.innerWidth, sw: document.documentElement.scrollWidth, cards: info};
}"""

STRESS = r"""([sel, txt]) => {
  const c = document.querySelector('article[data-mod="' + sel + '"]');
  const sv = c.querySelector('.module-state-value');
  if (!sv) return {none: true};
  sv.textContent = txt;
  const before = c.getBoundingClientRect().height;
  const r = sv.getBoundingClientRect();
  const out = {cardH: +c.getBoundingClientRect().height.toFixed(1), before: +before.toFixed(1),
    stateH: +r.height.toFixed(1), sw: sv.scrollWidth, cw: sv.clientWidth,
    cardScroll: c.scrollHeight - c.clientHeight};
  return out;
}"""

LONG = "Включено · измерение не подтверждено и требует повторной проверки на длинном окне наблюдения"
results = {}
port = m5c._free_port(); e2e.PORT = port
httpd = e2e._start_server(); threading.Thread(target=httpd.serve_forever, daemon=True).start()

def run(width, height, mobile):
    h = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        try:
            ctx = br.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile)
            ctx.add_init_script(e2e.TMA_STUB); ctx.route("**/api/**", h.handler)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:150]))
            page.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
            page.wait_for_selector('article[data-mod="mod_experience"]', timeout=25000)
            page.wait_for_timeout(700)
            base = page.evaluate(DUMP); base["errors"] = errs
            base["stressLongState"] = page.evaluate(STRESS, ["mod_experience", LONG])
            base["stressLongState320"] = page.evaluate(STRESS, ["mod_embeddings", LONG])
            page.screenshot(path=r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\shots\stress-%d.png" % width)
            ctx.close()
        finally:
            br.close()
    return base

for w, hh, mob in [(390, 844, True), (320, 568, True), (1440, 900, False)]:
    results["%d" % w] = run(w, hh, mob)
httpd.shutdown()
json.dump(results, open(r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\raw\probe2.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("done")

