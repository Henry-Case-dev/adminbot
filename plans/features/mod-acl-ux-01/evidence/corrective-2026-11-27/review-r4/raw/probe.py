import json, os, sys, threading, traceback

WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mod-acl-corrective-642636ad5987-b5ae3e38"
os.chdir(WT)
sys.path.insert(0, WT)

import tools.ui_mod_acl_m4_catalog_e2e as e2e
from playwright.sync_api import sync_playwright

# reuse the corrective harness (stubbed /api) without pytest fixtures
import importlib.util
spec = importlib.util.spec_from_file_location("m5c", os.path.join(WT, "tests", "test_mod_acl_ux_m5c_corrective_e2e.py"))
m5c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m5c)

PROBE = r"""() => {
  const out = {cards: [], stateTexts: [], vw: window.innerWidth, sw: document.documentElement.scrollWidth};
  document.querySelectorAll('article.module-card').forEach(c => {
    const r = c.getBoundingClientRect();
    const st = c.querySelector('.module-state-value');
    const lbl = c.querySelector('.module-control-row__label');
    const ts = c.querySelector('.module-tristate');
    const btns = [...c.querySelectorAll('.module-tristate-btn')];
    out.cards.push({
      id: c.getAttribute('data-mod'), h: r.height, w: r.width,
      stateText: st ? st.innerText : null,
      stateScroll: st ? {sw: st.scrollWidth, cw: st.clientWidth, oh: st.offsetHeight, lh: getComputedStyle(st).lineHeight, fs: getComputedStyle(st).fontSize} : null,
      labelText: lbl ? lbl.innerText : null,
      labelRect: lbl ? {y: lbl.getBoundingClientRect().top, h: lbl.getBoundingClientRect().height} : null,
      tristate: ts ? {h: ts.getBoundingClientRect().height, w: ts.getBoundingClientRect().width} : null,
      btns: btns.map(b => ({k: b.getAttribute('data-module-chat-tristate') || b.className, h: b.getBoundingClientRect().height, fs: getComputedStyle(b).fontSize})),
      open: (() => { const o = c.querySelector('[data-module-open]'); if (!o) return null; const b = o.getBoundingClientRect(); return {y: b.top, h: b.height, text: o.innerText.trim()}; })(),
      cardScrollH: c.scrollHeight, cardClientH: c.clientHeight,
      overflowY: c.scrollHeight - c.clientHeight
    });
  });
  const card = document.querySelector('article[data-mod="mod_experience"]');
  const btn = card && card.querySelector('[data-module-chat-tristate="on"]');
  if (btn) {
    btn.scrollIntoView({block: 'center'});
    const b = btn.getBoundingClientRect();
    const cx = b.left + b.width/2, cy = b.top + b.height/2;
    const at = dy => { const el = document.elementFromPoint(cx, cy+dy); if (!el) return null;
      const own = el.getAttribute && el.getAttribute('data-module-chat-tristate');
      if (own) return 'tristate:' + own;
      const op = el.getAttribute && el.getAttribute('data-module-open');
      if (op !== null && op !== undefined) return 'open';
      return 'other:' + el.tagName + '.' + String(el.className||'').slice(0,30); };
    out.btn = {h: b.height, w: b.width, top: b.top, bottom: b.bottom};
    out.probes = {m20: at(-20), m14: at(-14), c: at(0), p14: at(14), p20: at(20), m21: at(-21), p21: at(21)};
    out.pillXY = {x: cx, y: cy};
    const el2 = card.querySelector('.module-control-row__label');
    if (el2) { const q = el2.getBoundingClientRect(); out.labelCenter = {x: q.left+q.width/2, y: q.top+q.height/2, text: el2.innerText}; }
    const el3 = card.querySelector('.module-state');
    if (el3) { const q = el3.getBoundingClientRect(); out.stateCenter = {x: q.left+q.width/2, y: q.top+q.height/2, text: el3.innerText}; }
    const ob = card.querySelector('[data-module-open]');
    if (ob) { const q = ob.getBoundingClientRect(); const e = document.elementFromPoint(q.left+q.width/2, q.top+q.height/2);
      out.openCenter = e ? ((e.getAttribute && e.getAttribute('data-module-open') !== null && e.getAttribute('data-module-open') !== undefined) ? 'OPEN' : 'other:'+e.tagName+'.'+String(e.className||'').slice(0,30)) : null; }
  }
  return out;
}"""

results = {}
port = m5c._free_port()
e2e.PORT = port
httpd = e2e._start_server()
threading.Thread(target=httpd.serve_forever, daemon=True).start()

def run(width, height, mobile):
    h = m5c.Harness(e2e)
    with sync_playwright() as p:
        br = p.chromium.launch()
        try:
            ctx = br.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile)
            ctx.add_init_script(e2e.TMA_STUB)
            ctx.route("**/api/**", h.handler)
            page = ctx.new_page()
            errs, conerrs, failed = [], [], []
            page.on("pageerror", lambda e: errs.append(str(e)[:200]))
            page.on("console", lambda m: conerrs.append(m.text[:200]) if m.type == "error" else None)
            page.on("requestfailed", lambda r: failed.append(r.url[:120]))
            page.goto("http://127.0.0.1:%d/web/index.html#/modules" % port, wait_until="load")
            page.wait_for_selector('article[data-mod="mod_experience"]', timeout=25000)
            page.wait_for_timeout(700)
            probe = page.evaluate(PROBE)
            probe["errors"] = errs; probe["consoleErrors"] = conerrs; probe["failed"] = failed
            # positive control: tap pill center -> expect POST
            if probe.get("pillXY"):
                h.posts.clear()
                page.mouse.click(probe["pillXY"]["x"], probe["pillXY"]["y"])
                page.wait_for_timeout(700)
                probe["pillPosts"] = [pp["url"] for pp in h.posts]
                h.posts.clear()
                page.mouse.click(probe["labelCenter"]["x"], probe["labelCenter"]["y"])
                page.wait_for_timeout(700)
                probe["labelPosts"] = [pp["url"] for pp in h.posts]
                h.posts.clear()
                page.mouse.click(probe["stateCenter"]["x"], probe["stateCenter"]["y"])
                page.wait_for_timeout(700)
                probe["statePosts"] = [pp["url"] for pp in h.posts]
                h.posts.clear()
                page.mouse.click(probe["stateCenter"]["x"], probe["stateCenter"]["y"] + 18)
                page.wait_for_timeout(700)
                probe["stateBelowPosts"] = [pp["url"] for pp in h.posts]
                h.posts.clear()
            page.evaluate("() => window.scrollTo(0,0)")
            page.screenshot(path=r"C:\Users\main\AppData\Local\Temp\opencode\rev-modacl-r4\shots\__SHOT__%d.png" % width, full_page=False)
            ctx.close()
        finally:
            br.close()
    return probe

for w, hh, mob in [(390, 844, True), (320, 568, True), (1440, 900, False), (768, 1024, False)]:
    try:
        results["%dx%d" % (w, hh)] = run(w, hh, mob)
    except Exception:
        results["%dx%d" % (w, hh)] = {"crash": traceback.format_exc()[-800:]}

httpd.shutdown()
print(json.dumps(results, ensure_ascii=False, indent=1))
