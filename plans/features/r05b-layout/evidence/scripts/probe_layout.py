#!/usr/bin/env python3
"""R05B-LAYOUT local rendered probe (headless Chromium + loopback fixture).

Serves the real web/ files with the existing synthetic fixture; verifies
Modules width/grid columns, Status grid/brain alignment, and the heartbeat
tooltip placement/portal at 360px and near the viewport bottom.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
REPO = HERE.parents[5]
FIXTURE = REPO / "plans/features/r05-ux/evidence/scripts/fixture_server.py"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def post(base, path, payload=None):
    req = urllib.request.Request(base + path, data=json.dumps(payload or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or "{}")


def goto(page, base, route):
    page.goto(base + "/web/" + route, wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body.classList.contains('app-ready') && "
        "document.querySelector('.app-shell') && document.querySelector('.nc-page-frame')",
        timeout=20000)
    page.wait_for_timeout(900)


def measure_modules(page):
    return page.evaluate(r"""() => {
      const box = el => { if (!el) return null; const r = el.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width),
                h: Math.round(r.height), right: Math.round(r.right)}; };
      const catalog = document.querySelector('.module-catalog');
      const toolbar = document.querySelector('.module-toolbar');
      const list = document.querySelector('.module-list');
      const title = document.querySelector('.module-group-title');
      const groups = Array.from(document.querySelectorAll('.module-group')).map(g => {
        const l = g.querySelector('.module-list');
        const cs = l ? getComputedStyle(l) : null;
        const cols = cs ? cs.gridTemplateColumns.split(' ').filter(Boolean).length : 0;
        const cards = Array.from(g.querySelectorAll('.module-card'));
        return { count: l ? l.getAttribute('data-count') : null,
          actual: cards.length, cols,
          left: box(l) ? box(l).x : null, right: box(l) ? box(l).right : null,
          maxCardW: cards.length ? Math.round(Math.max(...cards.map(c => c.getBoundingClientRect().width))) : 0,
          cardOverflow: cards.some(c => c.scrollWidth > c.clientWidth + 1) };
      });
      const workTexts = Array.from(new Set(Array.from(
        document.querySelectorAll('[data-module-work]')).map(e => e.textContent.trim())));
      const workTitles = Array.from(new Set(Array.from(
        document.querySelectorAll('[data-module-work]')).map(e => e.getAttribute('title') || ''))).slice(0, 8);
      return { docOverflow: Math.max(0, document.documentElement.scrollWidth - innerWidth),
        mainOverflow: (() => { const m = document.querySelector('.scroll-area');
          return m ? Math.max(0, m.scrollWidth - m.clientWidth) : 0; })(),
        toolbar: box(toolbar), catalog: box(catalog), firstList: box(list),
        firstTitle: box(title), groups, workTexts, workTitles };
    }""")


def measure_status(page):
    return page.evaluate(r"""() => {
      const box = sel => { const el = document.querySelector(sel); if (!el) return null;
        const r = el.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width),
                h: Math.round(r.height), right: Math.round(r.right), bottom: Math.round(r.bottom)}; };
      const s = box('.nc-home-summary'), l = box('.nc-quick-links'),
        b = box('.nc-home-brain-frame'), m = box('.nc-models'),
        h = box('.nc-home-hero');
      const hero = document.querySelector('.nc-home-hero');
      return { hero: h, summary: s, links: l, brain: b, models: m,
        areas: hero ? getComputedStyle(hero).gridTemplateAreas : '',
        docOverflow: Math.max(0, document.documentElement.scrollWidth - innerWidth),
        mainOverflow: (() => { const el = document.querySelector('.scroll-area');
          return el ? Math.max(0, el.scrollWidth - el.clientWidth) : 0; })() };
    }""")


def probe_tooltip(page, vw, vh, bottom=False):
    page.set_viewport_size({"width": vw, "height": vh})
    page.wait_for_timeout(200)
    page.evaluate("""(bottom) => {
      const wrap = document.querySelector('.hb-wrap--ascii');
      if (!wrap) return;
      const sc = document.querySelector('.scroll-area');
      const wr = wrap.getBoundingClientRect();
      const sr = sc.getBoundingClientRect();
      const targetTop = bottom ? sr.bottom - 170 : wr.top - 10;
      const delta = bottom ? (wr.top - targetTop) : 0;
      if (sc && bottom) sc.scrollTop += delta;
    }""", bottom)
    page.wait_for_timeout(320)
    page.locator('.hb-wrap--ascii').focus()
    page.keyboard.press('Enter')
    page.wait_for_timeout(280)
    return page.evaluate("""() => {
      const t = document.getElementById('hb-tip');
      const w = document.querySelector('.hb-wrap--ascii');
      if (!t) return { open: false };
      const r = t.getBoundingClientRect();
      return { open: true, x: Math.round(r.x), y: Math.round(r.y),
        w: Math.round(r.width), h: Math.round(r.height),
        right: Math.round(r.right), bottom: Math.round(r.bottom),
        inViewport: r.left >= 0 && r.top >= 0 && r.right <= innerWidth + .5 && r.bottom <= innerHeight + .5,
        parent: t.parentElement ? t.parentElement.tagName : null,
        inBody: t.parentElement === document.body,
        classes: t.className,
        position: getComputedStyle(t).position,
        aria: w ? w.getAttribute('aria-describedby') : null,
        placement: w ? getComputedStyle(w).overflow : null,
        viewport: [innerWidth, innerHeight] };
    }""")


def probe_transition(page, base):
    page.set_viewport_size({"width": 1280, "height": 900})
    goto(page, base, "#/ai/llm")
    page.wait_for_selector("[data-model-center]", timeout=12000)
    page.wait_for_timeout(500)
    scene_before = page.evaluate("() => { const s = window.NeuralScene && window.NeuralScene.current; return s ? {reduced:s.reduced, mode:s._mode ? s._mode() : null, routeEpoch:s.vendor.routeEpoch||0} : null; }")
    page.evaluate(r"""() => {
      window.__r05bTransSnap = null;
      const capture = () => {
        if (window.__r05bTransSnap) return;
        const scene = window.NeuralScene && window.NeuralScene.current;
        const items = (scene && scene.vendor && scene.vendor.revealItems) || [];
        if (!items.length) return;
        const overlays = Array.from(document.querySelectorAll('.nc-decrypt-overlay'))
          .map(o => { const r = o.getBoundingClientRect();
            return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width),
                    h: Math.round(r.height), right: Math.round(r.right), bottom: Math.round(r.bottom)}; });
        const targets = items.map(it => {
          const t = it.target;
          const r = t && t.getBoundingClientRect ? t.getBoundingClientRect() : {width:0,height:0};
          const cls = t && t.className ? String(t.className) : '';
          return { cls, heroWrapper: cls.indexOf('nc-home-hero') >= 0,
            summary: cls.indexOf('nc-home-summary') >= 0,
            modelTable: cls.indexOf('nc-models') >= 0,
            quickLink: cls.indexOf('hub-card') >= 0,
            w: Math.round(r.width), h: Math.round(r.height),
            groupId: it.group ? it.group.id : null,
            startedAt: it.group ? it.group.startedAt : null,
            duration: it.group ? it.group.duration : null };
        });
        const hero = document.querySelector('.nc-home-hero');
        const hr = hero ? hero.getBoundingClientRect() : null;
        const coversHeroFull = overlays.some(o => hr && o.w >= hr.width - 2 &&
          o.h > (hr.height / 2));
        window.__r05bTransSnap = { count: items.length, overlays: overlays.length,
          hero: hr ? {w: Math.round(hr.width), h: Math.round(hr.height)} : null,
          targets, coversHeroFull };
      };
      const timer = setInterval(() => { capture(); if (window.__r05bTransSnap) clearInterval(timer); }, 8);
      setTimeout(() => clearInterval(timer), 3000);
      location.hash = '#/';
    }""")
    page.wait_for_timeout(1000)
    info = page.evaluate("() => window.__r05bTransSnap")
    if info is None:
        info = {"count": 0, "overlays": 0, "targets": [], "coversHeroFull": False}
    info["scene"] = scene_before
    return info


def continue_tooltip(page):
    page.keyboard.press('Escape')
    page.wait_for_timeout(120)
    esc_open = page.evaluate("() => !!document.getElementById('hb-tip')")
    page.locator('.hb-wrap--ascii').focus()
    page.keyboard.press('Enter')
    page.wait_for_timeout(160)
    before = page.evaluate("() => !!document.getElementById('hb-tip')")
    page.evaluate("""() => {
      const bar = document.querySelector('.nc-statusbar') || document.body;
      bar.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
    }""")
    page.wait_for_timeout(120)
    after = page.evaluate("() => !!document.getElementById('hb-tip')")
    return {"escapeClosed": not esc_open,
            "outside": {"before": before, "after": after}}


def probe_clipped(page):
    page.evaluate("""() => {
      const block = document.querySelector('.status-block');
      if (block) block.style.maxHeight = '220px';
      const wrap = document.querySelector('.hb-wrap--ascii');
      if (wrap) wrap.focus();
    }""")
    page.locator('.hb-wrap--ascii').focus()
    page.keyboard.press('Enter')
    page.wait_for_timeout(220)
    info = page.evaluate("""() => {
      const t = document.getElementById('hb-tip');
      if (!t) return { open: false };
      const r = t.getBoundingClientRect();
      return { open: true, x: Math.round(r.x), y: Math.round(r.y),
        right: Math.round(r.right), bottom: Math.round(r.bottom),
        inViewport: r.left >= 0 && r.top >= 0 && r.right <= innerWidth + .5 && r.bottom <= innerHeight + .5,
        inBody: t.parentElement === document.body,
        position: getComputedStyle(t).position, classes: t.className };
    }""")
    page.evaluate("() => { const b = document.querySelector('.status-block'); if (b) b.style.maxHeight = ''; }")
    page.keyboard.press('Escape')
    page.wait_for_timeout(80)
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    port = free_port()
    base = "http://127.0.0.1:%d" % port
    srv = subprocess.Popen([sys.executable, str(FIXTURE), "--port", str(port), "--root", str(REPO)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/__test/state", timeout=1).read()
            break
        except Exception:
            time.sleep(0.1)
    out = {"started_at": datetime.now(timezone.utc).isoformat(),
           "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO).decode().strip(),
           "modules": {}, "status": {}, "tooltip": {}, "errors": []}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium", headless=True, args=ARGS)
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            for w, h in [(390, 844), (768, 1024), (1280, 900), (1600, 1000), (1920, 1080)]:
                post(base, "/__test/reset")
                page.set_viewport_size({"width": w, "height": h})
                try:
                    goto(page, base, "#/modules")
                    page.wait_for_selector(".module-catalog", timeout=12000)
                    page.wait_for_timeout(700)
                    out["modules"][w] = measure_modules(page)
                    goto(page, base, "#/")
                    page.wait_for_selector(".nc-home-summary", timeout=12000)
                    page.wait_for_timeout(700)
                    out["status"][w] = measure_status(page)
                except Exception as e:
                    out["errors"].append(f"{w}: {e}")
            # Tooltip 360 and bottom viewport.
            post(base, "/__test/reset")
            page.set_viewport_size({"width": 360, "height": 800})
            goto(page, base, "#/")
            page.wait_for_selector(".hb-wrap--ascii", timeout=12000)
            out["tooltip"]["360_mid"] = probe_tooltip(page, 360, 800, bottom=False)
            out["tooltip"]["360_mid_close"] = continue_tooltip(page)
            page.set_viewport_size({"width": 360, "height": 800})
            out["tooltip"]["360_bottom"] = probe_tooltip(page, 360, 800, bottom=True)
            out["tooltip"]["360_bottom_close"] = continue_tooltip(page)
            out["tooltip"]["360_clipped"] = probe_clipped(page)
            post(base, "/__test/reset")
            try:
                out["transition"] = probe_transition(page, base)
            except Exception as e:
                out["errors"].append(f"transition: {e}")
            out["pageerrors"] = errs
            ctx.close()
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    pathlib.Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
