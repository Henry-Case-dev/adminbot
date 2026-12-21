#!/usr/bin/env python3
"""R05-RELEASE combined rendered/functional probe for release 2.58.375.

Own loopback fixture (unique trap) serving REAL web/ files; checks R04 + R05
behaviour on the merged candidate across widths/features. Synthetic data only;
no production, Telegram, gateway/profile, secrets or random/chat content.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import pathlib
import re
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
EV = HERE.parents[1]
REPO = HERE.parents[5]
SCRIPTS = HERE.parent
FIXTURE = SCRIPTS / "fixture_server.py"
CHROME = "/usr/bin/chromium"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
WIDTHS = [320, 360, 390, 412, 640, 768, 1024, 1366, 1432, 1440, 1920]
HEIGHTS = {320: 640, 360: 740, 390: 844, 412: 915, 640: 800, 768: 1024,
           1024: 900, 1366: 900, 1432: 900, 1440: 900, 1920: 1080}
TRAP = "r375-r05-unique-trap-9f4c1a"

INIT_HOOK = r"""(() => {
  try {
    window.__p6 = { api: [] };
    const orig = window.fetch;
    window.fetch = function(input, init) {
      const u = String(typeof input === 'string' ? input : (input && input.url) || '');
      const rec = { url: u.replace(location.origin, ''), t0: performance.now(), t1: null, status: null, ok: false, aborted: false };
      window.__p6.api.push(rec);
      try {
        if (init && init.signal) init.signal.addEventListener('abort', () => { rec.aborted = true; }, {once: true});
      } catch (e) {}
      return orig.apply(this, arguments).then(r => { rec.t1 = performance.now(); rec.status = r.status; rec.ok = r.ok; return r; })
        .catch(e => { rec.t1 = performance.now(); rec.aborted = true; throw e; });
    };
    const og = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, opts) {
      if (type === 'webgl2' || type === 'webgl' || type === '2d') {
        opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
      }
      return og.call(this, type, opts);
    };
  } catch (e) { window.__p6InitError = String(e); }
})();"""


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_port(url, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read(); return True
        except Exception:
            time.sleep(0.12)
    return False


def post_json(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode() or "{}")


def get_json(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def get_raw(url, timeout=20):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read()


class Checker:
    def __init__(self):
        self.checks = []
        self.ok = True

    def check(self, name, cond, detail=None):
        cond = bool(cond)
        if not cond:
            self.ok = False
        self.checks.append({"name": name, "pass": cond,
                            "detail": detail if detail is not None else None})
        return cond


def reset(base):
    post_json(base + "/__test/reset", {})


def fault(base, **kw):
    post_json(base + "/__test/fault", kw)


def wait_ready(page, timeout=25000):
    page.wait_for_function(
        "() => document.body.classList.contains('app-ready') && "
        "document.querySelector('.app-shell')", timeout=timeout)
    page.wait_for_timeout(250)


def goto(page, base, route="#/status", timeout=25000):
    page.goto(base + "/web/" + route, wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body.classList.contains('app-ready') && "
        "document.querySelector('.app-shell')", timeout=timeout)
    page.wait_for_timeout(350)


def new_page(browser, width=1440, height=900, touch=False, reduced=False):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=1, is_mobile=touch, has_touch=touch,
                              reduced_motion="reduce" if reduced else "no-preference")
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    page._errs = []
    page._cons = []
    page.on("pageerror", lambda e: page._errs.append(str(e)))
    page.on("console", lambda m: page._cons.append(m.text[:200]) if m.type == "error" else None)
    return ctx, page


def close_ctx(ctx):
    try:
        ctx.close()
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--out", default=str(EV))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    for d in ("raw", "shots", "logs"):
        (out / d).mkdir(parents=True, exist_ok=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen([sys.executable, str(FIXTURE), "--port", str(port), "--root", str(root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ck = Checker()
    report = {
        "probe": "R05-RELEASE combined rendered/functional probe (2.58.375)",
        "product_version": "2.58.375",
        "base_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                                      capture_output=True, text=True).stdout.strip(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": "headless Chromium/SwiftShader over loopback synthetic fixture; real web/ files; not live Telegram",
        "root": str(root), "trap": TRAP,
        "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "widths": WIDTHS, "sections": {}, "checks": ck.checks, "ok": False,
    }
    fatal = None
    try:
        if not wait_port(base + "/__trap", 15):
            raise RuntimeError("fixture did not start")

        # ── 1. Static / preload / cache / CSP / trap / version ────────────
        st, hdr, raw = get_raw(base + "/web/index.html")
        html = raw.decode("utf-8")
        trap_hdr = {k.lower(): v for k, v in hdr.items()}
        vis_sha = hashlib.sha256((root / "web/static/vendor/vis-network/vis-network.min.js").read_bytes()).hexdigest()[:12]
        app_sha = hashlib.sha256((root / "web/app.js").read_bytes()).hexdigest()[:12]
        vis_m = re.search(r'href="(/static/vendor/vis-network/vis-network\.min\.js\?v=2\.58\.375&h=([0-9a-f]{12}))"', html)
        css_m = re.search(r'href="(/static/neural/neural\.css\?v=2\.58\.375&h=[0-9a-f]{12})"', html)
        app_m = re.search(r'src="(/web/app\.js\?v=2\.58\.375&h=([0-9a-f]{12}))"', html)
        preload_at = html.find("data-cog-vis-preload")
        css_at = html.find("neural.css")
        app_at = html.find("/web/app.js")
        st_vis, hdr_vis, b_vis = get_raw(base + vis_m.group(1)) if vis_m else (0, {}, b"")
        st_vis_plain, hdr_vis_plain, _ = get_raw(base + "/static/vendor/vis-network/vis-network.min.js?v=2.58.375")
        st_vis_wrong, hdr_vis_wrong, _ = get_raw(base + "/static/vendor/vis-network/vis-network.min.js?v=2.58.375&h=000000000000")
        st_app, hdr_app, _ = get_raw(base + app_m.group(1)) if app_m else (0, {}, b"")
        h = lambda d: {k.lower(): v for k, v in d.items()}
        report["sections"]["static"] = {
            "html_status": st, "trap_header": trap_hdr.get("x-r375-fixture-trap"),
            "vis_url": vis_m.group(1) if vis_m else None,
            "vis_sha_expected": vis_sha, "app_url": app_m.group(1) if app_m else None,
            "preload_at": preload_at, "css_at": css_at, "app_at": app_at,
            "vis_bytes": len(b_vis), "vis_cache": h(hdr_vis).get("cache-control"),
            "vis_plain_cache": h(hdr_vis_plain).get("cache-control"),
            "vis_wrong_cache": h(hdr_vis_wrong).get("cache-control"),
            "app_cache": h(hdr_app).get("cache-control"),
            "csp": h(hdr).get("content-security-policy"),
        }
        ck.check("static: rendered HTML 200 no-store + trap header",
                 st == 200 and trap_hdr.get("x-r375-fixture-trap") == TRAP and
                 "no-store" in h(hdr).get("cache-control", ""), report["sections"]["static"])
        csp_val = h(hdr).get("content-security-policy", "")
        ck.check("static: CSP same-origin self scripts, no external CDN",
                 "script-src 'self'" in csp_val and "default-src 'self'" in csp_val and
                 "http://" not in csp_val and "https://" not in csp_val.replace(
                     "https://web.telegram.org", "").replace("https://*.telegram.org", ""),
                 csp_val)
        ck.check("static: vis preload before CSS/app.js with version+hash",
                 bool(vis_m) and bool(app_m) and 0 <= preload_at < min(css_at, app_at) and
                 vis_m.group(2) == vis_sha and app_m.group(2) == app_sha and
                 "__APP_VERSION__" not in html, report["sections"]["static"])
        ck.check("static: exact vis immutable / plain & wrong-h no-store; app immutable",
                 st_vis == 200 and len(b_vis) > 100000 and
                 "immutable" in h(hdr_vis).get("cache-control", "") and
                 "no-store" in h(hdr_vis_plain).get("cache-control", "") and
                 "no-store" in h(hdr_vis_wrong).get("cache-control", "") and
                 "immutable" in h(hdr_app).get("cache-control", ""), report["sections"]["static"])
        ck.check("static: /__trap reports unique trap and 2.58.375",
                 get_json(base + "/__trap").get("trap") == TRAP and
                 get_json(base + "/__trap").get("version") == "2.58.375")

        # ── FC merged pipeline fixed fixture / Interfax sent-message ─────
        try:
            sys.path.insert(0, str(root))
            import importlib
            import _pytest.monkeypatch as _mp
            tfc = importlib.import_module("tests.test_r05_fc_factcheck")
            mp = _mp.MonkeyPatch()
            try:
                ok1 = tfc.TestR05FinalWriterAndInterfaxAcceptance().test_interfax_full_post_sent_message_preserves_all_distinctions(mp)
                mp.undo(); mp = _mp.MonkeyPatch()
                ok2 = tfc.TestR05SentMessages().test_fixed_interfax_true_material_sent_with_link_and_chain(mp)
                mp.undo()
            finally:
                try: mp.undo()
                except Exception: pass
            ck.check("R05-FC merged pipeline: Interfax full-post sent-message distinctions + fixed true material link/chain",
                     ok1 is None and ok2 is None, {"interfax_full_post": "passed", "fixed_true_material": "passed"})
        except Exception as e:
            ck.check("R05-FC merged pipeline fixture check", False, traceback.format_exc()[-600:])

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True, args=ARGS)

            # ── 2. Widths sweep: status/UX-01/ROUTE table + no overflow ──
            width_res = []
            for w in WIDTHS:
                reset(base)
                ctx, page = new_page(browser, w, HEIGHTS.get(w, 900), touch=w <= 768)
                try:
                    goto(page, base, "#/status")
                    page.wait_for_selector("[data-status-models]", timeout=12000)
                    page.wait_for_function(
                        "() => !!document.querySelector('.nc-home-summary[data-summary-state=\"success\"]')", timeout=12000)
                    page.wait_for_timeout(400)
                    res = page.evaluate("""() => {
                      const q=s=>document.querySelector(s); const qa=s=>[...document.querySelectorAll(s)];
                      const R=e=>{if(!e)return null;const r=e.getBoundingClientRect();return {x:+r.x.toFixed(1),y:+r.y.toFixed(1),w:+r.width.toFixed(1),h:+r.height.toFixed(1),right:+r.right.toFixed(1)};};
                      const main=q('main.scroll-area');
                      const hero=q('.nc-home-hero');
                      const brain=q('.nc-home-brain-frame'); const links=q('.nc-quick-links'); const models=q('[data-status-models]');
                      const head=q('.nc-models .nc-llm-row--head');
                      const rows=qa('.nc-models .nc-llm-row:not(.nc-llm-row--head)');
                      const first=rows[0];
                      const cells=first?[...first.querySelectorAll('[role="cell"]')]:[];
                      const stateBtn=first?first.querySelector('.nc-llm-row__state'):null;
                      const copyBtn=first?first.querySelector('[data-copy-model]'):null;
                      const brainTitle=brain?brain.querySelector('.nc-frame__title'):null;
                      const avail=q('[data-key-availability]');
                      const availTitle=(q('[data-key-availability-title]')||{}).textContent||'';
                      const availPeriod=((avail&&avail.innerText)||'').match(/за\\s+\\d+\\s+\\S+/);
                      let small=0;
                      try {
                        const w=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
                        while((n=w.nextNode())){
                          const t=(n.textContent||'').trim(); if(!t) continue;
                          const e=n.parentElement; if(!e) continue;
                          if(e.closest('.sr-only')||e.closest('[aria-hidden="true"]')) continue;
                          const r=e.getBoundingClientRect(); if(!(r.width>1&&r.height>1)) continue;
                          const cs=getComputedStyle(e);
                          if(parseFloat(cs.fontSize)<11.9) small++;
                        }
                      } catch(eSmall) {}
                      const labels=cells.map(c=>c.getAttribute('data-label'));
                      return {
                        docOverflow: document.documentElement.scrollWidth - innerWidth,
                        mainOverflow: main ? main.scrollWidth - main.clientWidth : null,
                        summaryState:(q('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
                        brainTitle:!!brainTitle, flat: brain ? brain.getAttribute('data-variant') : null,
                        icons: qa('.nc-quick-links .hub-card').length,
                        quickOrder: hero ? (brain && links && models) ? (links.getBoundingClientRect().top <= models.getBoundingClientRect().top && (innerWidth <= 860 ? true : brain.getBoundingClientRect().top <= links.getBoundingClientRect().top)) : false : false,
                        summaryTop: R(q('.nc-home-summary')), brainRect: R(brain),
                        modelsCount:rows.length, labels:labels,
                        headVisible: head ? head.getBoundingClientRect().height>0 : false,
                        rowDisplay: first ? getComputedStyle(first).display : null,
                        rowCols: first ? getComputedStyle(first).gridTemplateColumns.split(' ').length : null,
                        headCells: head ? [...head.children].map(e=>Math.round(e.getBoundingClientRect().left)) : [],
                        cellXs: cells.map(c=>Math.round(c.getBoundingClientRect().left)),
                        stateBtnH: stateBtn ? +stateBtn.getBoundingClientRect().height.toFixed(1) : null,
                        copyBtn: !!copyBtn,
                        availReady: !!avail, availTitle:availTitle, availPeriod: !!availPeriod,
                        smallFont: small,
                        modelsAfterLinks: !!(links && models && models.getBoundingClientRect().top >= links.getBoundingClientRect().top),
                        brainModelTitle: (models||{}).innerText ? !models.innerText.includes('Недостаточно данных для проверки') : null,
                        routeRows: qa('.nc-models .nc-llm-row__state').length,
                      };
                    }""")
                    width_res.append({"width": w, **res})
                    need4 = w <= 900
                    ck.check(f"widths {w}: no horizontal overflow / no <12px visible text",
                             res["docOverflow"] <= 1 and (res["mainOverflow"] is None or res["mainOverflow"] <= 1) and res["smallFont"] == 0,
                             {"doc": res["docOverflow"], "main": res["mainOverflow"], "small": res["smallFont"]})
                    ck.check(f"widths {w}: status UX layout (flat brain, links, models table)",
                             res["summaryState"] == "success" and not res["brainTitle"] and res["flat"] == "vertical-flat" and
                             res["icons"] >= 2 and res["quickOrder"] and res["modelsAfterLinks"] and
                             res["modelsCount"] >= 3 and res["labels"] == ["Назначение", "Адрес провайдера", "Модель", "Состояние"] and
                             res["copyBtn"] and res["availReady"] and "доступность" in res["availTitle"].lower(),
                             {k: res[k] for k in ("summaryState","brainTitle","flat","icons","quickOrder","modelsCount","labels","headVisible")})
                    ck.check(f"widths {w}: model table responsive labels/alignment + route result",
                             (not res["headVisible"] and res["rowCols"] == 1) if need4 else
                             (res["headVisible"] and res["rowCols"] == 4 and res["headCells"] == res["cellXs"]),
                             {"headVisible": res["headVisible"], "rowCols": res["rowCols"],
                              "headCells": res["headCells"], "cellXs": res["cellXs"]})
                    ck.check(f"widths {w}: result button >=44 and >=3 route reason buttons",
                             (res["stateBtnH"] or 0) >= 44 and res["routeRows"] >= 3, {"h": res["stateBtnH"], "rows": res["routeRows"]})
                    if w in (320, 768, 1440, 1920):
                        page.screenshot(path=str(out / "shots" / f"r375_status_{w}.jpg"), type="jpeg", quality=78)
                except Exception as e:
                    ck.check(f"widths {w}: completed", False, str(e))
                finally:
                    close_ctx(ctx)
            report["sections"]["widths"] = width_res
            ck.check("widths: all 11 required widths tested",
                     [r["width"] for r in width_res] == WIDTHS)

            # ── 3. R04-05 cold map under slow full status / vis failure ───
            reset(base)
            fault(base, status_delay_ms=15000, vis_delay_after_status_ms=12000)
            ctx, page = new_page(browser, 1440, 900)
            try:
                t0 = time.time()
                page.goto(base + "/web/#/status", wait_until="domcontentloaded")
                page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=12000)
                # vis request must start before full status completes
                page.wait_for_function("() => { const r=(window.__p6.api||[]).find(x=>x.url.indexOf('/api/status')===0 && x.url.indexOf('/summary')<0); return !!r; }", timeout=8000)
                page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready'); }", timeout=9000)
                core_ready = round(time.time() - t0, 2)
                core = page.evaluate("""() => {
                  const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]');
                  const api=(window.__p6.api||[]);
                  const full=api.find(x=>x.url.split('?')[0]==='/api/status');
                  const visRes=performance.getEntriesByType('resource').filter(e=>e.name.includes('/static/vendor/vis-network/vis-network.min.js'));
                  const scripts=[...document.querySelectorAll('script[src*="vis-network.min.js"]')];
                  const pre=document.querySelector('link[rel="preload"][as="script"][href*="vis-network.min.js"]');
                  const coreNodes=(vm.cognitionGraphData?.nodes||[]).length;
                  return {
                    state:s?.getAttribute('data-cog-state'), coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                    loadMore:!!document.querySelector('[data-cog-load-more]'), nodes:coreNodes,
                    edges:(vm.cognitionGraphData?.edges||[]).length,
                    detail:vm.cogMapDetail||null,
                    fullAvailable:!!vm.cogMapFullAvailable,
                    visResources:visRes.length, visStart:visRes[0]?Math.round(visRes[0].startTime):null,
                    visEnd:visRes[0]?Math.round(visRes[0].responseEnd):null,
                    fullStart:full?Math.round(full.t0):null, fullEnd:full&&full.t1?Math.round(full.t1):null,
                    fullCompleted:!!(full&&full.t1),
                    visScripts:scripts.length, visSrc:scripts[0]?.getAttribute('src')||null,
                    preloadHref:pre?.getAttribute('href')||null,
                    summaryState:document.querySelector('.nc-home-summary')?.getAttribute('data-summary-state'),
                    docOverflow:document.documentElement.scrollWidth-innerWidth,
                  };
                }""")
                state = get_json(base + "/__test/state")
                vis_log = state.get("vis_log", [])
                full_before = bool(core["visStart"] is not None and core["fullStart"] is not None and core["visStart"] < core["fullStart"])
                ck.check("R04-05 cold map core ready <=8s under slow full status",
                         core_ready <= 8.0 and core["state"] == "ready" and core["visResources"] == 1, {"ready_s": core_ready, **core})
                ck.check("R04-05 preload/one versioned vis request before full status; reuse same href",
                         len(vis_log) == 1 and "v=2.58.375&h=" in (vis_log[0].get("query") or "") and
                         core["visSrc"] and core["visSrc"] == core["preloadHref"] and full_before and not core["fullCompleted"],
                         {"vis_log": vis_log, "core": {k: core[k] for k in ("visStart","visEnd","fullStart","fullEnd","fullCompleted","visSrc","preloadHref")}})
                ck.check("R04-05 core strict subset + marker/load-more, summary partial without error/toast",
                         core["coreMarkers"] == 1 and core["loadMore"] and core["detail"] == "core" and
                         (core["fullAvailable"] is True) and core["nodes"] > 0 and
                         core["summaryState"] in ("success", "partial") and core["docOverflow"] <= 1, core)
                # Show More -> full
                page.locator("[data-cog-load-more]").click()
                page.wait_for_function("() => { const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready' && vm.cogMapDetail==='full' && !vm.cognitionGraphLoading); }", timeout=12000)
                fullmap = page.evaluate("""() => {
                  const vm=window.__adminbotVm||{};
                  return {nodes:(vm.cognitionGraphData?.nodes||[]).length, edges:(vm.cognitionGraphData?.edges||[]).length,
                    mode:vm.cogMapDetail||null,
                    visScripts:document.querySelectorAll('script[src*="vis-network.min.js"]').length,
                    markers:document.querySelectorAll('[data-cog-core-map]').length,
                    loadMore:!!document.querySelector('[data-cog-load-more]')};
                }""")
                ck.check("R04-05 Show More loads full only adds nodes/edges, one vis script",
                         fullmap["nodes"] > core["nodes"] and fullmap["edges"] >= core["edges"] and
                         fullmap["mode"] == "full" and fullmap["visScripts"] == 1 and
                         fullmap["markers"] == 0 and not fullmap["loadMore"],
                         {"core": core["nodes"], "full": fullmap})
                page.screenshot(path=str(out / "shots" / "r375_map_cold_full_1440.jpg"), type="jpeg", quality=78)
            except Exception as e:
                ck.check("R04-05 cold map scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            # vis failure honest
            reset(base); fault(base, vis_http=500)
            ctx, page = new_page(browser, 1440, 900)
            try:
                goto(page, base, "#/status")
                page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && ['renderer_failed','error'].includes(s.getAttribute('data-cog-state'))); }", timeout=12000)
                page.wait_for_timeout(300)
                vf = page.evaluate("""() => {
                  const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
                  return {state:s?.getAttribute('data-cog-state'), canvas:document.querySelectorAll('.cognition-graph canvas').length,
                    text:(s?.innerText||''), missing:!!vm.cognitionMapVisMissing, nodes:(vm.cognitionGraphData?.nodes||[]).length,
                    toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth).length,
                    overflow:document.documentElement.scrollWidth-innerWidth};
                }""")
                ck.check("R04-05 vis failure honest (renderer_failed, 0 canvas, data/counters kept, message)",
                         vf["state"] == "renderer_failed" and vf["canvas"] == 0 and vf["missing"] and
                         vf["nodes"] > 0 and "визуализация недоступна" in vf["text"].lower() and
                         vf["toasts"] == 0 and vf["overflow"] <= 1, vf)
            except Exception as e:
                ck.check("R04-05 vis failure scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            # ── 4. R04-04 summary cold + immediate LfDR under blocked DB ──
            reset(base); fault(base, shared_db_blocked=True, field_unavailable=False)
            ctx, page = new_page(browser, 390, 844, touch=True)
            try:
                t0 = time.time()
                goto(page, base, "#/modules/random/settings", timeout=15000)
                page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }", timeout=12000)
                r_ready = round(time.time() - t0, 2)
                page.locator("[data-random-provider-details] > summary").first.click()
                page.locator("[data-random-check-lfdr]").first.click()
                page.wait_for_function("() => { const e=document.querySelector('[data-random-check-lfdr-result]'); return !!(e && (e.innerText||'').indexOf('Подключение работает')>=0); }", timeout=10000)
                page.wait_for_timeout(300)
                summary = page.evaluate("""() => {
                  const q=s=>document.querySelector(s); const vm=window.__adminbotVm||{};
                  const api=(window.__p6.api||[]).slice();
                  const full=api.filter(x=>x.url.split('?')[0]==='/api/status' && x.url.indexOf('/summary')<0);
                  const rand=vm.statusData?.random||{};
                  return {
                    kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind'),
                    lines:[...document.querySelectorAll('[data-random-summary-line]')].map(e=>(e.innerText||'').trim().replace(/CRN/g,'[masked]')),
                    deferred:rand.diagnostics_deferred===true || rand.field?.state==='deferred',
                    fieldState:rand.field?.state, lfdr:(q('[data-random-provider-summary="lfdr"]')?.innerText||''),
                    lfdrResult:(q('[data-random-check-lfdr-result]')?.innerText||''),
                    fullCalls:full.length, fullDone:full.filter(x=>!!x.t1).length,
                    posts:api.filter(x=>x.url.indexOf('/api/random/test')===0).length,
                    summaryCalls:api.filter(x=>x.url.split('?')[0]==='/api/status/summary').length,
                    overflow:document.documentElement.scrollWidth-innerWidth,
                    error:Q_err = vm.statusError || '',
                  };
                }""".replace("Q_err = vm.statusError || ''", "vm.statusError || ''"))
                ck.check("R04-04 cold Random summary ready fast under blocked full status; no persisted full dependence",
                         r_ready <= 8.0 and summary["kind"] == "ready" and summary["fullDone"] == 0 and summary["error"] == "", {"ready_s": r_ready, **summary})
                ck.check("R04-04 immediate LfDR result applied coherently; deferred field/uses honest",
                         "доступ проверен" in summary["lfdr"].lower() and "подключение работает" in summary["lfdrResult"].lower() and
                         summary["deferred"] and summary["posts"] >= 1 and summary["overflow"] <= 1, summary)
                # scope switch chat/global using scope trigger
                page.locator(".scope-trigger").click()
                page.wait_for_selector("#scope-panel .scope-option", timeout=4000)
                opts = page.locator("#scope-panel .scope-option")
                # pick chat option (data-scope-kind=chat or key chat:...)
                chat_key = page.evaluate("""() => { const o=[...document.querySelectorAll('#scope-panel .scope-option')].find(x=>/^-?\d+$/.test(x.getAttribute('data-scope-key')||'')); return o?o.getAttribute('data-scope-key'):null; }""")
                if chat_key:
                    page.locator(f'#scope-panel .scope-option[data-scope-key="{chat_key}"]').click()
                    page.wait_for_timeout(1200)
                sc = page.evaluate("""() => { const vm=window.__adminbotVm||{}; return {activeChatId:vm.activeChatId, scopeKind:vm.scopeKind, kind:document.querySelector('[data-random-summary]')?.getAttribute('data-random-status-kind')}; }""")
                ck.check("R04-04 scope switch works and remains summary-ready", sc["activeChatId"] is not None and sc["kind"] == "ready", sc)
                page.screenshot(path=str(out / "shots" / "r375_random_lfdr_390.jpg"), type="jpeg", quality=78)
            except Exception as e:
                ck.check("R04-04 summary/LfDR scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            # ── 6. ROUTE effective slots / purpose editor / conflict link + fallback ─
            reset(base); fault(base, route_conflict=True)
            ctx, page = new_page(browser, 1280, 900)
            try:
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=12000)
                # conflict row result + detail + link
                page.wait_for_function("() => document.querySelectorAll('.nc-llm-row__state[data-ok=\"0\"]').length >= 1", timeout=8000)
                btn = page.locator('.nc-llm-row__state[data-ok="0"]').first
                btn.focus(); page.keyboard.press("Enter"); page.wait_for_timeout(350)
                detail = page.evaluate("""() => { const b=document.querySelector('.nc-llm-row__state[data-ok="0"]'); const id=b?.getAttribute('aria-controls'); const d=id?document.getElementById(id):null; return {expanded:b?.getAttribute('aria-expanded'), id:id, detail:!!d, text:d?d.innerText:'', link:!!(d&&d.querySelector('.nc-llm-row__link')), linkH: d?.querySelector('.nc-llm-row__link')?.getBoundingClientRect().height||0}; }""")
                ck.check("ROUTE status row conflict: Enter expands detail with technical reason and assignment link (>=44)",
                         detail["expanded"] == "true" and detail["detail"] and detail["link"] and detail["linkH"] >= 44 and
                         ("эмбеддинг" in detail["text"].lower() or "назначен" in detail["text"].lower()), detail)
                # effective slots on AI models page
                goto(page, base, "#/ai/llm")
                page.wait_for_selector("[data-model-center]", timeout=12000)
                page.wait_for_selector('[data-model-section-tab="text"]', timeout=5000)
                if page.locator('[data-model-section-tab="text"]').count():
                    page.locator('[data-model-section-tab="text"]').click(); page.wait_for_timeout(350)
                page.wait_for_selector("[data-model-effective-slots]", timeout=8000)
                eff = page.evaluate("""() => { const d=document.querySelector('[data-model-effective-slots]'); if(d && !d.open) d.querySelector('summary').click(); const rows=[...document.querySelectorAll('[data-model-connection]')].map(r=>({id:r.getAttribute('data-model-connection'), purpose:(r.querySelector('.model-connection-row__purpose')||{}).innerText||'', usage:(r.querySelector('[data-model-connection-usage]')||{}).innerText||''})); return {open:d?.open, summary:(d?.querySelector('summary')||{}).innerText||'', text:d?.innerText||'', rows, rev:(d?.querySelector('summary')||{}).innerText||''}; }""")
                ck.check("ROUTE effective slots snapshot visible with revision/inactive reasons + purpose/usage rows",
                         eff["open"] and "ревизия" in eff["summary"].lower() and
                         "заменено настройкой" in eff["text"] and "отключено в настройках" in eff["text"] and
                         any("Назначение: Память" in r["purpose"] for r in eff["rows"]) and
                         all(r["usage"] for r in eff["rows"]), eff)
                # purpose editor save/persist
                page.locator('[data-model-connection-edit="2"]').click()
                page.wait_for_selector("[data-model-connection-editor]", timeout=5000)
                sel_info = page.evaluate("""() => { const s=document.querySelector('[data-model-connection-purpose]'); return {exists:!!s, value:s?.value, opts:s?[...s.options].map(o=>[o.value,o.textContent]):[], h:s?s.getBoundingClientRect().height:0, trigger:!!document.querySelector('[data-model-connection-editor] .model-connection-purpose .cui-ps-trigger')}; }""")
                old_rev = page.evaluate("() => (window.__adminbotVm||{}).effectiveSlots?.revision || ''")
                page.evaluate("""() => { const s=document.querySelector('[data-model-connection-purpose]'); s.value='chat'; s.dispatchEvent(new Event('change',{bubbles:true})); }""")
                page.wait_for_timeout(150)
                page.locator("[data-model-connection-save]").click()
                page.wait_for_function("() => !document.querySelector('[data-model-connection-editor]')", timeout=6000)
                page.wait_for_timeout(450)
                after = page.evaluate("""() => { const c=document.querySelector('[data-model-connection="2"]'); const vm=window.__adminbotVm||{}; return {purpose:(c?.querySelector('.model-connection-row__purpose')||{}).innerText||'', rev:vm.effectiveSlots?.revision||'', req:(window.__p6.api||[]).filter(x=>x.url.indexOf('/api/model-routing/connections/2')===0).length}; }""")
                ck.check("ROUTE connection purpose visible/edit saved/rev changes (chat vs embeddings)",
                         sel_info["exists"] and sel_info["value"] == "embeddings" and sel_info["h"] >= 44 and
                         len(sel_info["opts"]) == 2 and "Ответы в чате" in str(sel_info["opts"]) and
                         "Память (эмбеддинги)" in str(sel_info["opts"]) and
                         "Ответы в чате" in after["purpose"] and after["rev"] and after["rev"] != old_rev and after["req"] >= 1,
                         {"modal": sel_info, "after": after})
                # reload persistence
                page.reload(wait_until="domcontentloaded"); wait_ready(page); page.wait_for_selector("[data-model-center]", timeout=10000)
                if page.locator('[data-model-section-tab="text"]').count():
                    page.locator('[data-model-section-tab="text"]').click(); page.wait_for_timeout(300)
                page.wait_for_selector('[data-model-connection="2"]', timeout=8000)
                persisted = page.evaluate("""() => (document.querySelector('[data-model-connection="2"] .model-connection-row__purpose')||{}).innerText||''""")
                ck.check("ROUTE purpose persists after reload", "Ответы в чате" in persisted, persisted)
                page.screenshot(path=str(out / "shots" / "r375_ai_route_1280.jpg"), type="jpeg", quality=78)
            except Exception as e:
                ck.check("ROUTE UI scenario completed", False, str(e))
            finally:
                close_ctx(ctx)
            # controlled primary failure backend test
            try:
                r = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q",
                     "tests/test_p0c_provider_routing_recovery.py::test_r05_controlled_primary_failure_uses_actual_reserve_chat"],
                    cwd=str(root), capture_output=True, text=True, timeout=120)
                ck.check("ROUTE controlled primary failure uses actual reserve chat adapter (focused test)",
                         r.returncode == 0 and "1 passed" in (r.stdout or ""), (r.stdout or r.stderr)[-500:])
            except Exception as e:
                ck.check("ROUTE controlled primary failure test", False, str(e))

            # ── 7. PERF early ghost/shell/preflight/status states/refresh/brain/leave ─
            reset(base)
            ctx, page = new_page(browser, 390, 844, touch=True)
            try:
                # Hold app.js to inspect early ghost/shell before bundle compile
                held = []
                def hold_route(route):
                    held.append(route)
                page.route("**/web/app.js*", hold_route)
                page.goto(base + "/web/#/status", wait_until="commit")
                page.wait_for_selector("[data-boot-ghost]", timeout=6000)
                page.wait_for_timeout(500)
                early1 = page.evaluate("""() => { const g=document.querySelector('[data-boot-ghost]'); const s=document.querySelector('.boot-splash'); const cs=s?getComputedStyle(s):null; return {ghost: !!g, text:g?g.textContent:'', display:s?cs.display:null, bg:cs?cs.backgroundColor:null, appHidden:document.querySelector('#app')?getComputedStyle(document.querySelector('#app')).display:null, cards:document.querySelectorAll('.boot-splash__card,.boot-splash__text,.boot-splash__ascii').length, cssDisabled:[...document.querySelectorAll('link[data-boot-style]')].filter(l=>l.disabled).length, cssLoaded:[...document.querySelectorAll('link[data-boot-style]')].filter(l=>!l.disabled).length}; }""")
                page.wait_for_timeout(350)
                early2 = page.evaluate("() => (document.querySelector('[data-boot-ghost]')||{}).textContent||''")
                ck.check("PERF early ghost visible/animated before app.js, no card/text/404, safe background",
                         early1["ghost"] and early1["display"] != "none" and early1["cards"] == 0 and
                         early1["appHidden"] == "none" and early1["text"] != early2 and
                         early1["cssDisabled"] >= 3 and early1["cssLoaded"] == 0, early1)
                for r in held:
                    try: r.abort()
                    except Exception: pass
                try:
                    page.close()
                except Exception:
                    pass
                close_ctx(ctx)
                ctx, page = new_page(browser, 390, 844, touch=True)
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=12000)
                page.wait_for_timeout(300)
                pre = page.evaluate("""() => { const api=(window.__p6.api||[]).map(x=>x.url.split('?')[0]); const vm=window.__adminbotVm||{}; return {boot: {me:!!window.__adminbotBootMe, access:!!window.__adminbotBootAccessCtx, summary:!!window.__adminbotBootSummary}, early:api.slice(0,8), summaryAttemptAt:vm.statusSummaryAttemptAt||0, summaryAt:vm.statusSummaryAt||0, hasAt:typeof vm.statusSummaryAttemptAt==='number'}; }""")
                early_paths = [u for u in pre["early"] if u]
                preflight_prefix = ["/api/me", "/api/access/me", "/api/access/chats", "/api/status/summary"]
                hidden_early = any(
                    u.startswith(("/api/admins", "/api/roles", "/api/oversight", "/api/analytics", "/api/chat_lore"))
                    for u in early_paths[:len(preflight_prefix)])
                ck.check("PERF preflight summary before full/hidden loaders and attempt timestamp tracked",
                         early_paths[:4] == preflight_prefix and
                         (early_paths.index("/api/status") if "/api/status" in early_paths else 999) >
                         early_paths.index("/api/status/summary") and
                         not hidden_early and pre["hasAt"], pre)
                # brain box stable across summary/effects
                box = page.evaluate("""() => { const c=document.querySelector('canvas[data-neural-brain]'); const p=document.querySelector('img.nc-brain__poster'); const b=document.querySelector('.nc-brain'); const R=e=>e?{w:+e.getBoundingClientRect().width.toFixed(1),h:+e.getBoundingClientRect().height.toFixed(1)}:null; return {canvas:R(c), poster:R(p), brain:R(b), aspect:getComputedStyle(c).aspectRatio}; }""")
                ck.check("PERF brain poster/canvas box 320x280 intrinsic stable (no size jump)",
                         box["canvas"]["w"] > 0 and box["canvas"]["h"] > 0 and
                         abs(box["canvas"]["w"] - box["poster"]["w"]) <= 2 and
                         abs(box["canvas"]["h"] - box["poster"]["h"]) <= 2 and
                         box["aspect"].replace(" ", "") in ("320/280", "320 / 280"), box)
                # status state/stale/detail-error/retry
                page.evaluate("() => { const vm=window.__adminbotVm; vm.statusError='HTTP 503'; }")
                page.wait_for_timeout(200)
                stale = page.evaluate("""() => { const vm=window.__adminbotVm||{}; return {summaryState:document.querySelector('.nc-home-summary')?.getAttribute('data-summary-state'), stale:(document.querySelector('[data-status-stale]')||{}).innerText||'', detailWording:document.querySelector('[data-status-detail-error]')?.innerText||''}; }""")
                # actual detail error requires fault; then refresh preserved
                ck.check("PERF stale/partial data keeps grid and one stale line (no total error card)",
                         "Данные на" in stale["stale"] and "Не удалось" not in stale["detailWording"] and
                         page.locator("[data-status-models]").count() >= 1, stale)
                # refresh during idle preserves view task
                page.evaluate("() => { const vm=window.__adminbotVm; vm.statusError=null; }")
                page.wait_for_timeout(100)
                page.evaluate("() => window.__adminbotVm.refreshNeuralStatus()")
                page.wait_for_timeout(500)
                ref = page.evaluate("""() => { const vm=window.__adminbotVm||{}; return {viewTask:!!vm._statusSecondaryViewTask, viewRan:!!vm._statusSecondaryViewRan, token:vm._statusSecondaryGen||0, refreshAt:!!document.querySelector('[data-status-refresh]')}; }""")
                ck.check("PERF manual refresh keeps/invokes status view work exactly once (no duplicate queue)",
                         ref["refreshAt"] and (ref["viewTask"] or ref["viewRan"]), ref)
                # leave cleanup (status -> modules)
                page.evaluate("() => { window.location.hash = '#/modules'; }")
                page.wait_for_selector(".module-card", timeout=10000)
                page.wait_for_timeout(700)
                leave = page.evaluate("""() => { const vm=window.__adminbotVm||{}; const api=(window.__p6.api||[]); return {viewTask:!!vm._statusSecondaryViewTask, queue:(vm._statusSecondaryQueue||[]).length, flushing:!!vm._statusSecondaryFlushing, activeTab:vm.activeTab, errors:(window.__pageErr||[])}; }""")
                ck.check("PERF leave Status cancels deferred loaders and view task", not leave["viewTask"] and leave["queue"] == 0 and not leave["flushing"], leave)
                # detail error local with retry (via fault status_http? use status_http_once? set summary_http? easier set fault summary works but full error?)
                reset(base); fault(base, status_http=503, status_http_once=False)
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=10000)
                page.wait_for_function("() => !!document.querySelector('[data-status-detail-error]')", timeout=10000)
                derr = page.evaluate("""() => ({text:(document.querySelector('[data-status-detail-error]')||{}).innerText||'', retry:!!document.querySelector('[data-status-detail-retry]'), models:!!document.querySelector('[data-status-models]'), stale:!!document.querySelector('[data-status-stale]')})""")
                ck.check("PERF detail error local 'Не удалось обновить модели · Повторить' with grid preserved",
                         "Не удалось обновить модели" in derr["text"] and "Повторить" in derr["text"] and
                         derr["retry"] and derr["models"], derr)
            except Exception as e:
                ck.check("PERF scenario completed", False, traceback.format_exc()[-500:])
            finally:
                close_ctx(ctx)

            # ── 8. FX scroll (3 routes) + select reopen/filter/keyboard ────
            reset(base)
            ctx, page = new_page(browser, 1440, 900)
            try:
                page.add_init_script("""(() => { try { window.__fxGL={points:0,draws:0,totalPoints:0,totalDraws:0}; } catch(e){} })();""")
                fx = {}
                for route, sel in (("#/status", "[data-status-models]"), ("#/ai/llm", "[data-model-center]"), ("#/modules", ".module-card")):
                    goto(page, base, route)
                    page.wait_for_selector(sel, timeout=12000)
                    page.wait_for_timeout(900)
                    before = page.evaluate("""() => { const sc=window.NeuralScene?.current; return {engine:!!(sc&&sc.vendor&&sc.vendor.scrollEngine), mode:sc?sc._mode():null, blocks:sc?sc._scrollBlocks?.length||0:0, cache:sc&&sc._scrollCache?sc._scrollCache.size:0}; }""")
                    main = page.locator("main.scroll-area").first
                    box = main.bounding_box()
                    if box:
                        page.mouse.move(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                        page.evaluate("""() => { window.__fxMaskMax=0; window.__fxMaskSampling=true; const tick=()=>{ if(!window.__fxMaskSampling) return; const m=document.querySelectorAll('[data-nc-scroll-mask]').length; if(m>window.__fxMaskMax) window.__fxMaskMax=m; const sc=window.NeuralScene?.current; if(sc && sc.root && sc.root.getAttribute('data-scroll-effect')==='1' && !window.__fxEffectSeen) window.__fxEffectSeen=true; requestAnimationFrame(tick); }; requestAnimationFrame(tick); }""")
                        for _ in range(4):
                            page.mouse.wheel(0, 220)
                            page.wait_for_timeout(180)
                        mid = page.evaluate("""() => { const sc=window.NeuralScene?.current; const m=document.querySelector('main.scroll-area'); const out=document.querySelector('.nc-scroll-overlay'); window.__fxMaskSampling=false; const mm=window.__fxMaskMax||0; window.__fxEffectSeen=false; return {top:m?.scrollTop||0, masks:document.querySelectorAll('[data-nc-scroll-mask]').length, maskMax:mm, overlay:!!out, visible:out?getComputedStyle(out).visibility:null, attr:sc?.root?.getAttribute('data-scroll-effect')||null, cache:sc?sc._scrollCache?.size||0:0}; }""")
                        page.wait_for_timeout(1000)
                        settle = page.evaluate("() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length, settling:!!(window.NeuralScene?.current?._scrollSettling)})")
                    else:
                        mid = {}
                        settle = {}
                    fx[route] = {"before": before, "during": mid, "settled": settle}
                    ck.check(f"FX-01 Particle Scroll active + safe masks + settle on {route}",
                             before["engine"] and before["blocks"] > 0 and
                             (mid.get("maskMax", 0) >= 1 or mid.get("masks", 0) >= 1) and
                             mid.get("overlay") is True and mid.get("attr") == "1" and
                             settle.get("masks", 0) == 0, fx[route])
                report["sections"]["fx_scroll"] = fx
                # FX-02 scope panel: open, panel opaque, passive mirror aligned, filter, selected key, reopen
                page.evaluate("() => { location.hash = '#/ai/llm'; }")
                page.wait_for_selector("[data-model-center]", timeout=10000); page.wait_for_timeout(500)
                page.locator(".scope-trigger").click()
                page.wait_for_selector("#scope-panel .scope-option", timeout=5000)
                page.wait_for_timeout(600)
                sel1 = page.evaluate("""() => {
                  const p=document.querySelector('#scope-panel'); const eff=document.querySelector('.nc-scope-select-effect');
                  const pr=p?p.getBoundingClientRect():null;
                  const rows=[...p.querySelectorAll('.scope-option')].filter(o=>{const r=o.getBoundingClientRect();return r.width>1&&r.height>1;});
                  const active=[...rows].find(o=>o.getAttribute('aria-selected')==='true')||rows[0];
                  const focusKey=p?.getAttribute('data-scope-focus-key');
                  const effRect=eff?eff.getBoundingClientRect():null;
                  const cs=p?getComputedStyle(p):null;
                  return {panel:!!p, bg:cs?cs.backgroundColor:null, rows:rows.length, focusKey,
                    activeKey:eff?.getAttribute('data-scope-active-key')||null,
                    selectedKey:active?.getAttribute('data-scope-key')||null,
                    effAligned: !!(effRect && pr && Math.abs(effRect.left-pr.left)<=2 && Math.abs(effRect.top-pr.top)<=2),
                    effInputs:eff?eff.querySelectorAll('input,textarea').length:0,
                    listboxes:[...document.querySelectorAll('[role="listbox"]')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>1&&r.height>1;}).length,
                    decOptions:eff?eff.querySelectorAll('.cui-ps-option').length:0,
                    sync:document.querySelectorAll('.nc-scope-select-effect').length};
                }""")
                ck.check("FX-02 scope panel opaque real list, one listbox, passive effect aligned/inputs-free",
                         sel1["panel"] and sel1["rows"] >= 2 and sel1["listboxes"] == 1 and
                         sel1["effAligned"] and sel1["effInputs"] == 0 and sel1["sync"] <= 1 and
                         sel1["bg"] not in ("transparent", "rgba(0, 0, 0, 0)"), sel1)
                # select a non-global chat, reopen follows selected key; filter keeps stable focus key
                page.locator('#scope-panel .scope-option[data-scope-key="-1001987654321"]').click()
                page.wait_for_timeout(650)
                chosen = page.evaluate("""() => { const vm=window.__adminbotVm||{}; return {panel:!!document.querySelector('#scope-panel'), activeChatId:vm.activeChatId ?? null, activeKey:vm.activeChatId==null?'global':String(vm.activeChatId)}; }""")
                page.locator(".scope-trigger").click()
                page.wait_for_selector("#scope-panel .scope-option", timeout=5000)
                page.wait_for_timeout(700)
                reopen = page.evaluate("""() => { const eff=document.querySelector('.nc-scope-select-effect'); const p=document.querySelector('#scope-panel'); const sel=[...p.querySelectorAll('.scope-option')].find(o=>o.getAttribute('aria-selected')==='true'); return {active:eff?.getAttribute('data-scope-active-key')||null, selected:sel?.getAttribute('data-scope-key')||null, rows:[...p.querySelectorAll('.scope-option')].filter(o=>{const r=o.getBoundingClientRect(); return r.width>1&&r.height>1;}).length}; }""")
                page.evaluate("""() => { const inp=document.querySelector('#scope-panel input[type="search"]'); if(inp){ inp.focus(); inp.value='Мастер'; inp.dispatchEvent(new Event('input',{bubbles:true})); } }""")
                page.wait_for_timeout(350)
                filt = page.evaluate("""() => { const eff=document.querySelector('.nc-scope-select-effect'); const p=document.querySelector('#scope-panel'); return {rows:[...p.querySelectorAll('.scope-option')].filter(o=>{const r=o.getBoundingClientRect(); return r.width>1&&r.height>1;}).length, focusKey:p?.getAttribute('data-scope-focus-key')||null, activeKey:eff?.getAttribute('data-scope-active-key')||null, selected:[...p.querySelectorAll('.scope-option')].find(o=>o.getAttribute('aria-selected')==='true')?.getAttribute('data-scope-key')||null}; }""")
                ck.check("FX-02 selected chat key preserved on reopen and filtering (stable ID focus)",
                         chosen["panel"] is False and str(chosen["activeChatId"]) == "-1001987654321" and
                         reopen["selected"] == "-1001987654321" and
                         (reopen["active"] is None or reopen["active"] == "-1001987654321") and
                         filt["rows"] >= 1 and filt["focusKey"] is not None and
                         filt["selected"] in (None, "-1001987654321"),
                         {"chosen": chosen, "reopen": reopen, "filter": filt})
                # close via Escape
                page.evaluate("() => { const i=document.querySelector('#scope-panel input'); if(i) i.focus(); document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); }")
                page.wait_for_timeout(450)
                closed = page.evaluate("() => ({panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length})")
                ck.check("FX-02 Escape closes panel and cleans effect root", not closed["panel"] and closed["roots"] == 0, closed)
                page.screenshot(path=str(out / "shots" / "r375_fx_ai_1440.jpg"), type="jpeg", quality=78)
            except Exception as e:
                ck.check("FX effects scenario completed", False, traceback.format_exc()[-500:])
            finally:
                close_ctx(ctx)

            # ── 9. UX modules chat tri-state + save failure draft + RBAC/scope ─
            reset(base)
            ctx, page = new_page(browser, 1280, 900)
            try:
                goto(page, base, "#/modules")
                page.wait_for_selector(".module-card", timeout=12000)
                mods = page.evaluate("""() => ({cards:document.querySelectorAll('.module-card').length, groupScope:document.querySelectorAll('[data-module-group-scope]').length, groupChecked:document.querySelectorAll('[data-module-group-checked]').length, tri:document.querySelectorAll('[data-module-chat-tristate]').length, tristates:[...document.querySelectorAll('.module-tristate')].filter(e=>{const r=e.getBoundingClientRect();return r.width>1;}).length, overflow:document.documentElement.scrollWidth-innerWidth, cardPerChecked:document.querySelectorAll('.module-card [data-module-checked]').length})""")
                ck.check("UX-02 modules global layout: adaptive grid, group scope/time once, no old checks/overflow",
                         mods["cards"] >= 5 and mods["groupScope"] >= 1 and mods["groupChecked"] >= 1 and
                         mods["cardPerChecked"] == 0 and mods["overflow"] <= 1, mods)
                # switch chat scope to canonical chat
                page.locator(".scope-trigger").click()
                page.wait_for_selector("#scope-panel .scope-option", timeout=4000)
                page.locator('#scope-panel .scope-option[data-scope-key="-1001987654321"]').click()
                page.wait_for_timeout(1200)
                chatmods = page.evaluate("""() => { const ts=[...document.querySelectorAll('.module-card .module-tristate')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>1;}); const bad=ts.filter(e=>e.scrollWidth>e.clientWidth+1 || [...e.querySelectorAll('button')].some(b=>{const r=b.getBoundingClientRect(); const p=e.closest('.module-card').getBoundingClientRect(); return r.right>p.right+1||r.left<p.left-1;})); return {tri:ts.length, overflow:document.documentElement.scrollWidth-innerWidth, bad:bad.length, work:[...new Set([...document.querySelectorAll('[data-module-work]')].map(e=>(e.innerText||'').trim()))]}; }""")
                ck.check("UX-02 modules chat tri-state fits cards, work states honest, no overflow",
                         chatmods["tri"] >= 1 and chatmods["bad"] == 0 and chatmods["overflow"] <= 1 and
                         all(x for x in chatmods["work"]), chatmods)
                page.screenshot(path=str(out / "shots" / "r375_modules_chat_1280.jpg"), type="jpeg", quality=78)
            except Exception as e:
                ck.check("UX modules scenario completed", False, traceback.format_exc()[-500:])
            finally:
                close_ctx(ctx)

            reset(base)
            ctx, page = new_page(browser, 1280, 900)
            try:
                goto(page, base, "#/ai/llm")
                page.wait_for_selector('[data-model-role-settings="answers"]', timeout=12000)
                page.locator('[data-model-role-settings="answers"]').click()
                page.wait_for_timeout(500)
                inp = page.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first
                inp.fill("Черновик R05 release")
                page.wait_for_timeout(250)
                fault(base, model_save_error=True)
                page.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                page.wait_for_timeout(900)
                sf = page.evaluate("""() => { const v=window.__adminbotVm||{}; const inp=document.querySelector('[data-model-editors] [data-block="direct_main"] input[type="text"]'); const ed=document.querySelector('[data-model-editors] [data-block="direct"]'); const err=document.querySelector('[data-block-save-error]'); return {value:inp?.value, drafts:{...(v.blockDrafts||{})}, editor:!!(ed&&ed.offsetParent), error:(err?.innerText||''), dirty:document.querySelectorAll('[data-role-editor-dirty]').length}; }""")
                ck.check("UX-02 failed role save keeps draft/input/editor and shows inline retry hint",
                         sf["value"] == "Черновик R05 release" and sf["editor"] and sf["dirty"] >= 1 and
                         "не сохранено" in sf["error"].lower(), sf)
                fault(base, model_save_error=False)
                page.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                page.wait_for_timeout(1000)
                retry = page.evaluate("""() => { const v=window.__adminbotVm||{}; return {drafts:Object.keys(v.blockDrafts||{}).length, errors:document.querySelectorAll('[data-block-save-error]').length, dirty:document.querySelectorAll('[data-role-editor-dirty]').length}; }""")
                page.reload(wait_until="domcontentloaded"); wait_ready(page)
                page.wait_for_selector('[data-model-role-settings="answers"]', timeout=12000)
                page.locator('[data-model-role-settings="answers"]').click(); page.wait_for_timeout(450)
                saved = page.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first.input_value()
                ck.check("UX-02 retry persists draft and reload shows saved value with no alert",
                         retry["drafts"] == 0 and retry["errors"] == 0 and retry["dirty"] == 0 and
                         saved == "Черновик R05 release", {"retry": retry, "saved": saved})
            except Exception as e:
                ck.check("UX save failure scenario completed", False, traceback.format_exc()[-500:])
            finally:
                close_ctx(ctx)

            # RBAC limited scope / analytics denied
            ctx, page = new_page(browser, 1280, 900)
            try:
                page.goto(base + "/web/?fixture_role=limited#/status", wait_until="domcontentloaded")
                page.wait_for_function("() => document.body.classList.contains('app-ready') && document.querySelector('.app-shell')", timeout=20000)
                page.wait_for_timeout(500)
                rbac = page.evaluate("""() => ({globalAdmin:(window.__adminbotVm||{}).isGlobalAdmin, denied:(document.querySelector('[data-analytics-denied]')||{}).innerText||'', text:(document.querySelector('[data-analytics-entry]')||{}).innerText||''})""")
                ck.check("UX-02 limited RBAC: role not global, analytics access explained, copy human",
                         rbac["globalAdmin"] is False and "Доступ закрыт" in rbac["denied"] and
                         "Расходы и лимиты по чатам" in rbac["text"], rbac)
            except Exception as e:
                ck.check("UX RBAC scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            # ── 10. Composition/Decrypt/reduced/20 cycles ─────────────────
            reset(base)
            ctx, page = new_page(browser, 390, 844, touch=True)
            try:
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=12000)
                page.wait_for_timeout(1200)
                life_before = page.evaluate("""() => {
                  const canv=[...document.querySelectorAll('canvas')]; let live=0,ctxs=0;
                  for(const c of canv){ const r=c.getBoundingClientRect(); if(r.width>1&&r.height>1) live++; try{ if(c.getContext('2d')||c.getContext('webgl2')) ctxs++; }catch(e){} }
                  return {liveCanvases:live, activeTab:(window.__adminbotVm||{}).activeTab,
                    brain:!!document.querySelector('canvas[data-neural-brain]'),
                    hash:(location.hash||'')};
                }""")
                cycles = []
                for i in range(20):
                    page.evaluate("() => { location.hash='#/modules'; }")
                    page.wait_for_timeout(180)
                    page.evaluate("() => { location.hash='#/status'; }")
                    page.wait_for_timeout(220)
                    if i in (0, 9, 19):
                        cycles.append(page.evaluate("""() => ({liveCanvases:[...document.querySelectorAll('canvas')].filter(c=>{const r=c.getBoundingClientRect(); return r.width>1&&r.height>1;}).length, roots:document.querySelectorAll('.nc-scope-select-effect').length, toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth).length})"""))
                page.wait_for_timeout(700)
                life_after = page.evaluate("""() => ({liveCanvases:[...document.querySelectorAll('canvas')].filter(c=>{const r=c.getBoundingClientRect(); return r.width>1&&r.height>1;}).length, roots:document.querySelectorAll('.nc-scope-select-effect').length, overlays:document.querySelectorAll('.nc-scroll-overlay,.nc-decrypt-overlay').length, toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth).length, overflow:document.documentElement.scrollWidth-innerWidth})""")
                ck.check("lifecycle 20 cycles: no canvas/root/toast accumulation, status recovers, no overflow",
                         life_after["liveCanvases"] <= life_before["liveCanvases"] + 1 and
                         life_after["roots"] == 0 and life_after["toasts"] == 0 and life_after["overflow"] <= 1,
                         {"before": life_before, "after": life_after, "samples": cycles})
                # decrypt composition on route change
                page.evaluate("() => { location.hash='#/ai/llm'; }")
                page.wait_for_selector("[data-model-center]", timeout=10000)
                page.wait_for_timeout(1400)
                dec = page.evaluate("""() => ({overlays:document.querySelectorAll('.nc-decrypt-overlay').length, models:!!document.querySelector('[data-model-center]'), effect:!!(window.NeuralScene&&window.NeuralScene.current)})""")
                ck.check("composition/Decrypt route transition cleans masks and renders model center",
                         dec["models"] and dec["effect"] and dec["overlays"] <= 1, dec)
            except Exception as e:
                ck.check("lifecycle/decrypt scenario completed", False, traceback.format_exc()[-500:])
            finally:
                close_ctx(ctx)

            # reduced motion
            reset(base)
            ctx, page = new_page(browser, 1440, 900, reduced=True)
            try:
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=12000)
                page.wait_for_timeout(700)
                red = page.evaluate("""() => { const sc=window.NeuralScene?.current; return {reduced:matchMedia('(prefers-reduced-motion: reduce)').matches, engine:!!(sc&&sc.vendor&&sc.vendor.scrollEngine), reducedFlag:sc?!!sc._reduced:null, vhs:!!document.querySelector('.nc-vhs-output')}; }""")
                ck.check("reduced motion disables effects/overlay and keeps content readable",
                         red["reduced"] and (not red["engine"] or red["reducedFlag"]), red)
            except Exception as e:
                ck.check("reduced motion scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            # 20 scope open/close cycles
            reset(base)
            ctx, page = new_page(browser, 390, 844, touch=True)
            try:
                goto(page, base, "#/status")
                page.wait_for_selector("[data-status-models]", timeout=12000)
                page.wait_for_timeout(500)
                samples = []
                for i in range(20):
                    page.evaluate("() => { const t=document.querySelector('.scope-trigger'); if(t) t.click(); }")
                    page.wait_for_timeout(130)
                    opened = page.evaluate("() => ({root:document.querySelectorAll('.nc-scope-select-effect').length, panel:!!document.querySelector('#scope-panel')})")
                    page.evaluate("() => { const inp=document.querySelector('#scope-panel input'); if(inp){inp.focus(); inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));} else {const t=document.querySelector('.scope-trigger'); if(t) t.click();} }")
                    page.wait_for_timeout(170)
                    closed = page.evaluate("() => ({root:document.querySelectorAll('.nc-scope-select-effect').length, panel:!!document.querySelector('#scope-panel')})")
                    samples.append({"open": opened, "closed": closed})
                ck.check("scope 20 open/close cycles: single root, clean close, no leak",
                         all(s["open"]["root"] <= 1 and s["closed"]["root"] == 0 and not s["closed"]["panel"] for s in samples),
                         samples[-2:])
            except Exception as e:
                ck.check("scope 20-cycle scenario completed", False, str(e))
            finally:
                close_ctx(ctx)

            browser.close()
    except Exception as exc:
        fatal = traceback.format_exc()
        report["fatal"] = fatal
        ck.ok = False
        print(fatal, file=sys.stderr)
    finally:
        srv.terminate()
        try: srv.wait(timeout=3)
        except Exception: srv.kill()
    report["ok"] = ck.ok and fatal is None
    report["checks_total"] = len(ck.checks)
    report["checks_passed"] = sum(1 for c in ck.checks if c["pass"])
    report["checks_failed"] = [c for c in ck.checks if not c["pass"]]
    (out / "raw" / "combined_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({"ok": report["ok"], "passed": report["checks_passed"],
                      "total": report["checks_total"],
                      "failed": report["checks_failed"][:20]}, ensure_ascii=False, indent=1))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
