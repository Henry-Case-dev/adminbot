#!/usr/bin/env python3
"""R05-UX rendered capture: baseline / after screenshots and measurable checks.

Serves the REAL web/ files through the local synthetic fixture server (no
production, no Telegram, no secrets). Captures the same synthetic data at
360/390/768/1280/1920 CSS px, text zoom, keyboard, and fault/empty/long states.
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
SCRIPTS = HERE.parent
EVIDENCE = SCRIPTS.parent
REPO = HERE.parents[5]
FIXTURE = SCRIPTS / "fixture_server.py"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]

WIDTHS = [
    (360, 740, True),
    (390, 844, True),
    (768, 1024, True),
    (1280, 900, False),
    (1920, 1080, False),
]
TABS = [("text", "text"), ("media", "media"), ("embed", "embed"),
        ("reliability", "reliability")]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http_post(base: str, path: str, payload=None):
    data = json.dumps(payload or {}).encode()
    req = urllib.request.Request(base + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or "{}")


def reset(base: str):
    return http_post(base, "/__test/reset", {})


def fault(base: str, **kw):
    return http_post(base, "/__test/fault", kw)


MEASURE_JS = r"""() => {
  const vis = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.display !== 'none' &&
      cs.visibility !== 'hidden';
  };
  const small = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walk.nextNode())) {
    const t = (n.textContent || '').trim();
    if (!t) continue;
    const el = n.parentElement;
    if (!el || !vis(el)) continue;
    if (el.closest('[aria-hidden="true"]')) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize || '0');
    if (fs > 0 && fs < 11.9) {
      small.push({ text: t.slice(0, 48), size: Math.round(fs * 10) / 10,
                   tag: el.tagName, cls: String(el.className || '').slice(0, 80) });
      if (small.length >= 24) break;
    }
  }
  const tinyTargets = [];
  document.querySelectorAll('button, a, input, select, [role="button"], [role="tab"]').forEach((el) => {
    if (!vis(el)) return;
    const cs0 = getComputedStyle(el);
    const cls0 = String(el.className || '');
    if (cls0.indexOf('sr-only') >= 0 || cls0.indexOf('nc-native-select-hidden') >= 0 ||
        cs0.opacity === '0' || cs0.pointerEvents === 'none') return;
    const r = el.getBoundingClientRect();
    if (r.width < 4 && r.height >= 40) return; // visually hidden native backing control
    if (r.width < 43.5 || r.height < 43.5) {
      tinyTargets.push({
        tag: el.tagName, text: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 42),
        w: Math.round(r.width), h: Math.round(r.height),
        cls: String(el.className || '').slice(0, 80)
      });
    }
  });
  const scope = document.querySelector('[data-nav-scope]');
  const scopeText = scope ? scope.innerText.replace(/\s+/g, ' ').trim() : '';
  const frame = document.querySelector('.nc-home-brain-frame');
  const brainTitle = frame ? !!frame.querySelector('.nc-frame__title') : null;
  const brainBox = frame ? frame.getBoundingClientRect() : null;
  const summary = document.querySelector('.nc-home-summary');
  const sumBox = summary ? summary.getBoundingClientRect() : null;
  const hdr = document.querySelector('header.header-sticky, header.main-header');
  const scopeBtn = document.querySelector('[data-nav-scope] .scope-trigger');
  const scopeBtnBox = scopeBtn ? scopeBtn.getBoundingClientRect() : null;
  const brand = document.querySelector('.nc-brand--top b, .nc-brand--side b');
  const brandBox = brand ? brand.getBoundingClientRect() : null;
  const main = document.querySelector('.scroll-area');
  const docOverflow = Math.max(document.documentElement.scrollWidth,
    document.body.scrollWidth) - window.innerWidth;
  const mainOverflow = main ? main.scrollWidth - main.clientWidth : 0;
  return {
    title: document.title,
    url: location.hash,
    viewport: [window.innerWidth, window.innerHeight],
    docOverflow: Math.max(0, docOverflow),
    mainOverflow: Math.max(0, mainOverflow),
    smallFonts: small,
    smallFontCount: small.length,
    tinyTargets: tinyTargets.slice(0, 30),
    tinyTargetCount: tinyTargets.length,
    scopeText: scopeText,
    scopeBadges: document.querySelectorAll('[data-nav-scope] .badge').length,
    scopeKind: scopeBtn ? scopeBtn.getAttribute('data-scope-kind') : null,
    scopeTriggerBox: scopeBtnBox ? { x: Math.round(scopeBtnBox.x), w: Math.round(scopeBtnBox.width), h: Math.round(scopeBtnBox.height) } : null,
    headerFit: hdr ? (hdr.getAttribute('data-header-fit') || '') : '',
    brandText: brand ? (brand.textContent || '').trim() : '',
    brandBox: brandBox ? { x: Math.round(brandBox.x), w: Math.round(brandBox.width),
      right: Math.round(brandBox.right), clipped: !!(brandBox.right > window.innerWidth - 1) } : null,
    brainTitle: brainTitle,
    brainBox: brainBox ? { x: Math.round(brainBox.x), y: Math.round(brainBox.y),
      w: Math.round(brainBox.width), h: Math.round(brainBox.height) } : null,
    summaryBox: sumBox ? { x: Math.round(sumBox.x), y: Math.round(sumBox.y),
      w: Math.round(sumBox.width), h: Math.round(sumBox.height) } : null,
    appReady: document.body.classList.contains('app-ready'),
    activeTab: (document.querySelector('.nc-page-frame__title') || {}).textContent || '',
  };
}"""


def wait_ready(page):
    page.wait_for_function(
        "() => document.body.classList.contains('app-ready') && "
        "document.querySelector('.app-shell') && "
        "document.querySelector('.nc-page-frame')",
        timeout=20000,
    )
    page.wait_for_timeout(1300)


def goto(page, base, hash_route):
    page.goto(base + "/web/" + hash_route, wait_until="domcontentloaded")
    wait_ready(page)
    page.wait_for_timeout(900)


def shot(page, out: pathlib.Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out / name), type="jpeg", quality=78,
                    full_page=False)


def record(raw, key, data):
    raw[key] = data


def scroll_to_selector(page, selector):
    ok = page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el) return false;
          el.scrollIntoView({block: 'start'});
          return true;
        }""", selector)
    page.wait_for_timeout(650)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="before")
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--outdir", default=str(EVIDENCE))
    ap.add_argument("--skip-interactions", action="store_true")
    args = ap.parse_args()
    out = pathlib.Path(args.outdir)
    shots = out / "shots"
    rawdir = out / "raw"
    shots.mkdir(parents=True, exist_ok=True)
    rawdir.mkdir(parents=True, exist_ok=True)
    port = free_port()
    base = "http://127.0.0.1:%d" % port
    srv = subprocess.Popen(
        [sys.executable, str(FIXTURE), "--port", str(port),
         "--root", str(pathlib.Path(args.root).resolve())],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/__test/state", timeout=1).read()
            break
        except Exception:
            time.sleep(0.1)
    raw = {"tag": args.tag, "started_at": datetime.now(timezone.utc).isoformat(),
           "root": str(pathlib.Path(args.root).resolve()),
           "widths": {}, "errors": []}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                        headless=True, args=ARGS)
            for w, h, touch in WIDTHS:
                reset(base)
                ctx = browser.new_context(
                    viewport={"width": w, "height": h},
                    device_scale_factor=1,
                    is_mobile=touch, has_touch=touch,
                    ignore_https_errors=True,
                )
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                wm = {"width": w, "height": h, "touch": touch, "pages": {}}
                # Status
                try:
                    goto(page, base, "#/")
                    page.wait_for_selector(".nc-home-summary", timeout=12000)
                    page.wait_for_timeout(800)
                    shot(page, shots, f"{args.tag}_status_{w}.jpg")
                    wm["pages"]["status"] = page.evaluate(MEASURE_JS)
                    if scroll_to_selector(page, "[data-status-health]"):
                        shot(page, shots, f"{args.tag}_status_health_{w}.jpg")
                    if scroll_to_selector(page, ".nc-models"):
                        shot(page, shots, f"{args.tag}_status_models_{w}.jpg")
                    if scroll_to_selector(page, ".status-graph"):
                        shot(page, shots, f"{args.tag}_status_map_{w}.jpg")
                except Exception as e:
                    raw["errors"].append(f"status {w}: {e}")
                # AI models tabs
                try:
                    goto(page, base, "#/ai/llm")
                    page.wait_for_selector("[data-model-center]", timeout=12000)
                    page.wait_for_timeout(1200)
                    for sid, _ in TABS:
                        try:
                            tab = page.locator(f'[data-model-section-tab="{sid}"]')
                            tab.click(timeout=4000)
                            page.wait_for_timeout(650)
                            page.evaluate("() => { const m = document.querySelector('.scroll-area'); if (m) m.scrollTop = 0; }")
                            shot(page, shots, f"{args.tag}_ai_{sid}_{w}.jpg")
                            wm["pages"]["ai_" + sid] = page.evaluate(MEASURE_JS)
                        except Exception as e:
                            raw["errors"].append(f"ai {sid} {w}: {e}")
                except Exception as e:
                    raw["errors"].append(f"ai {w}: {e}")
                # Modules
                try:
                    goto(page, base, "#/modules")
                    page.wait_for_selector(".module-catalog", timeout=12000)
                    page.wait_for_timeout(1000)
                    shot(page, shots, f"{args.tag}_modules_{w}.jpg")
                    wm["pages"]["modules"] = page.evaluate(MEASURE_JS)
                except Exception as e:
                    raw["errors"].append(f"modules {w}: {e}")
                # Text zoom (CSS zoom 1.25) on narrow and desktop
                if w in (390, 1280):
                    try:
                        goto(page, base, "#/")
                        page.wait_for_selector(".nc-home-summary", timeout=12000)
                        page.evaluate("() => { document.documentElement.style.zoom = '1.25'; }")
                        page.wait_for_timeout(400)
                        shot(page, shots, f"{args.tag}_status_textzoom_{w}.jpg")
                        wm["pages"]["status_textzoom"] = page.evaluate(MEASURE_JS)
                        page.evaluate("() => { document.documentElement.style.zoom = ''; }")
                        goto(page, base, "#/ai/llm")
                        page.evaluate("() => { document.documentElement.style.zoom = '1.25'; }")
                        page.wait_for_timeout(400)
                        shot(page, shots, f"{args.tag}_ai_textzoom_{w}.jpg")
                        wm["pages"]["ai_textzoom"] = page.evaluate(MEASURE_JS)
                        page.evaluate("() => { document.documentElement.style.zoom = ''; }")
                        goto(page, base, "#/modules")
                        page.wait_for_selector(".module-catalog", timeout=12000)
                        page.evaluate("() => { document.documentElement.style.zoom = '1.25'; }")
                        page.wait_for_timeout(400)
                        shot(page, shots, f"{args.tag}_modules_textzoom_{w}.jpg")
                        wm["pages"]["modules_textzoom"] = page.evaluate(MEASURE_JS)
                    except Exception as e:
                        raw["errors"].append(f"textzoom {w}: {e}")
                # Keyboard: mobile height reduced while a search input is focused
                if w == 390:
                    try:
                        goto(page, base, "#/modules")
                        page.wait_for_selector(".module-search", timeout=12000)
                        page.locator(".module-search").focus()
                        page.set_viewport_size({"width": 390, "height": 430})
                        page.wait_for_timeout(500)
                        shot(page, shots, f"{args.tag}_modules_keyboard_390.jpg")
                        wm["pages"]["modules_keyboard"] = page.evaluate(MEASURE_JS)
                        goto(page, base, "#/ai/llm")
                        page.wait_for_selector("[data-model-center-search] input", timeout=12000)
                        page.locator("[data-model-center-search] input").focus()
                        page.set_viewport_size({"width": 390, "height": 430})
                        page.wait_for_timeout(500)
                        shot(page, shots, f"{args.tag}_ai_keyboard_390.jpg")
                        wm["pages"]["ai_keyboard"] = page.evaluate(MEASURE_JS)
                    except Exception as e:
                        raw["errors"].append(f"keyboard 390: {e}")
                wm["pageerrors"] = errs
                raw["widths"][str(w)] = wm
                ctx.close()

            if not args.skip_interactions:
                reset(base)
                ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                          device_scale_factor=1)
                try:
                    ctx.grant_permissions(["clipboard-read", "clipboard-write"],
                                          origin=base)
                except Exception:
                    pass
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                inter = {}
                # Status problem / stale / stopped / map empty (fresh page each time)
                for name, payload in [
                    ("status_problem", {"status_problem": True}),
                    ("status_stale", {"status_stale": True}),
                    ("status_stopped", {"status_bot_state": "stopped"}),
                    ("cog_zero", {"cog_zero_nodes": True}),
                ]:
                    reset(base)
                    fault(base, **payload)
                    try:
                        pg = ctx.new_page()
                        goto(pg, base, "#/")
                        pg.wait_for_selector(".nc-home-summary", timeout=12000)
                        pg.wait_for_timeout(1400)
                        if name.startswith("cog"):
                            scroll_to_selector(pg, ".status-graph")
                        if name == "status_stopped":
                            scroll_to_selector(pg, "[data-status-health]")
                        shot(pg, shots, f"{args.tag}_{name}_1280.jpg")
                        info = pg.evaluate(MEASURE_JS)
                        vm = pg.evaluate("() => { const v = window.__adminbotVm; return v ? { heart: v.heartbeatLabel || '', stale: !!(v.neuralStatusFreshness && v.neuralStatusFreshness.stale) } : null; }")
                        info["vm"] = vm
                        if name == "status_stale":
                            txt = pg.locator('[data-status-health]').inner_text()
                            info["staleTextShown"] = ('устарел' in txt)
                        if name == "status_stopped":
                            info["actions"] = pg.locator('[data-status-health] .status-health__bot-actions button').all_inner_texts()
                            btn = pg.locator('[data-status-health] .status-health__bot-actions button').first
                            if btn.count():
                                btn.click()
                                pg.wait_for_timeout(350)
                                info["confirmDialog"] = pg.locator('.modal-backdrop').inner_text() if pg.locator('.modal-backdrop').count() else ''
                                cancel = pg.locator('.modal-backdrop button', has_text='Отмена')
                                if cancel.count():
                                    cancel.first.click()
                                    pg.wait_for_timeout(200)
                        if name == "cog_zero":
                            txt = pg.locator('.status-graph').inner_text()
                            info["hasZeroReason"] = ('нет фактов' in txt)
                            info["loadMoreButtons"] = pg.locator('.status-graph button', has_text='Показать больше').count()
                            info["dbCounters"] = txt[:400]
                        inter[name] = info
                        pg.close()
                    except Exception as e:
                        raw["errors"].append(f"{name}: {e}")
                # Health filter buttons + logs period + copy model ID
                reset(base)
                fault(base, status_problem=True)
                try:
                    pg = ctx.new_page()
                    goto(pg, base, "#/")
                    pg.wait_for_selector("[data-logs-filter=\"ERROR\"]", timeout=12000)
                    pg.wait_for_timeout(900)
                    info = {}
                    info["errorsBtn"] = pg.locator('[data-logs-filter="ERROR"]').inner_text()
                    info["period"] = pg.locator('[data-log-period]').inner_text()
                    pg.locator('[data-logs-filter="ERROR"]').click()
                    pg.wait_for_timeout(700)
                    info["stateAfterErrorClick"] = pg.evaluate("() => { const v = window.__adminbotVm; return v ? { logLevel: v.logLevel, logSummaryOnly: v.logSummaryOnly } : null; }")
                    info["logsVisible"] = pg.locator('[data-status-logs], .status-logs, #status-logs').first.is_visible() if pg.locator('[data-status-logs], .status-logs, #status-logs').count() else False
                    info["scrollTop"] = pg.evaluate("() => { const m = document.querySelector('.scroll-area'); return m ? m.scrollTop : 0; }")
                    pg.locator('[data-logs-filter="WARNING"]').click()
                    pg.wait_for_timeout(500)
                    info["stateAfterWarnClick"] = pg.evaluate("() => { const v = window.__adminbotVm; return v ? { logLevel: v.logLevel, logSummaryOnly: v.logSummaryOnly } : null; }")
                    # copy full model ID
                    pg.evaluate("() => { const m = document.querySelector('.scroll-area'); if (m) m.scrollTop = 0; }")
                    pg.wait_for_timeout(200)
                    mtext = pg.locator('.nc-llm-row__model-text').first.inner_text()
                    pg.locator('[data-copy-model]').first.click()
                    pg.wait_for_timeout(400)
                    try:
                        clip = pg.evaluate("async () => await navigator.clipboard.readText()")
                    except Exception as e:
                        clip = "read-error: " + str(e)
                    info["copyButton"] = pg.locator('[data-copy-model]').first.inner_text()
                    info["modelText"] = mtext
                    info["clipboard"] = clip
                    info["copyMatches"] = (clip == mtext)
                    inter["status_health_copy"] = info
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"status health/copy: {e}")
                reset(base)
                # AI open editor: adjacency/focus/return/dirty-draft preservation
                try:
                    pg = ctx.new_page()
                    goto(pg, base, "#/ai/llm")
                    pg.wait_for_selector("[data-model-center]", timeout=12000)
                    pg.wait_for_timeout(900)
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(700)
                    shot(pg, shots, f"{args.tag}_ai_editor_1280.jpg")
                    info = pg.evaluate("""() => {
                      const ed = document.querySelector('[data-model-editors] [data-block="direct"]');
                      const roles = document.querySelector('.model-role-grid');
                      const active = document.activeElement;
                      const er = ed ? ed.getBoundingClientRect() : null;
                      const rr = roles ? roles.getBoundingClientRect() : null;
                      const btn = document.querySelector('[data-model-role-settings="answers"]');
                      return {
                        active: active ? { tag: active.tagName, type: active.type || '',
                          placeholder: active.placeholder || '', cls: String(active.className || ''),
                          inEditor: !!(ed && active && ed.contains(active)) } : null,
                        title: (document.querySelector('[data-model-editors] .prov-title') || {}).innerText || '',
                        headerText: (document.querySelector('[data-model-editors] [data-block="direct"] header') || {}).innerText || '',
                        draftBadgeBefore: document.querySelectorAll('[data-role-editor-dirty]').length,
                        editorGap: (er && rr) ? Math.round(er.top - rr.bottom) : null,
                        editorTop: er ? Math.round(er.top) : null,
                        roleBottom: rr ? Math.round(rr.bottom) : null,
                        settingsBtnText: btn ? btn.innerText.trim() : '',
                        settingsExpanded: btn ? btn.getAttribute('aria-expanded') : null,
                        draftVisible: (document.querySelector('[data-model-editors] [data-block="direct"] .prov-body') || {}).innerText || ''
                      };
                    }""")
                    # type draft, verify marker, cancel, check focus return and draft preserved
                    first_input = pg.locator('[data-model-editors] [data-block="direct"] input[type="text"]').first
                    first_input.fill("Черновик ответа R05")
                    pg.wait_for_timeout(350)
                    info["draftBadgeAfterEdit"] = pg.locator('[data-role-editor-dirty]').count()
                    shot(pg, shots, f"{args.tag}_ai_editor_dirty_1280.jpg")
                    pg.locator('[data-model-editors] [data-block="direct"] [data-role-editor-close]').click()
                    pg.wait_for_timeout(350)
                    info["afterCancel"] = pg.evaluate("""() => {
                      const a = document.activeElement;
                      const b = document.querySelector('[data-model-role-settings="answers"]');
                      return {
                        editorVisible: !!(document.querySelector('[data-model-editors] [data-block="direct"]') &&
                          document.querySelector('[data-model-editors] [data-block="direct"]').offsetParent),
                        focusReturned: !!(a && b && a === b),
                        activeTag: a ? a.tagName : '',
                        activeAttr: a ? (a.getAttribute && a.getAttribute('data-model-role-settings')) : null,
                        editorOpenCount: document.querySelectorAll('[data-model-editors] [data-block="direct"]').length
                      };
                    }""")
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(500)
                    info["draftAfterReopen"] = pg.locator('[data-model-editors] [data-block="direct"] input[type="text"]').first.input_value()
                    info["draftBadgeReopen"] = pg.locator('[data-role-editor-dirty]').count()
                    inter["ai_editor"] = info
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"ai editor: {e}")
                reset(base)
                # AI editor save + persisted value after reload, then provider search technical alias
                try:
                    pg = ctx.new_page()
                    goto(pg, base, "#/ai/llm")
                    pg.wait_for_selector("[data-model-center]", timeout=12000)
                    pg.wait_for_timeout(700)
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(500)
                    first_input = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first
                    first_input.fill("DeepSeek V4.1 Flash R05")
                    pg.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                    pg.wait_for_timeout(1200)
                    save_info = pg.evaluate("() => { const v = window.__adminbotVm; return v ? { toast: v.toast ? (v.toastMsg || v.toastText || '') : '' } : null; }")
                    # reload and reopen to verify persisted value
                    pg.reload(wait_until="domcontentloaded")
                    wait_ready(pg)
                    pg.wait_for_timeout(600)
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(500)
                    saved = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first.input_value()
                    inter["ai_editor_save"] = {"toast": save_info, "savedValue": saved,
                                               "draftBadgeAfterSave": pg.locator('[data-role-editor-dirty]').count()}
                    # close editor and test technical search
                    pg.locator('[data-model-editors] [data-block="direct"] [data-role-editor-close]').click()
                    pg.wait_for_timeout(300)
                    search = pg.locator('[data-model-center-search] input')
                    search.fill("circuit breaker")
                    pg.wait_for_timeout(600)
                    body_txt = pg.locator('main').inner_text()
                    search_info = {
                        "hasHumanPause": ('Пауза после ошибок' in body_txt),
                        "visibleConfigItems": pg.locator('[data-config-group] .card[data-cfg-key], [data-config-group] [data-cfg-key]').evaluate_all(
                            "els => els.filter(e => e.offsetParent !== null).length"),
                        "advancedOpen": pg.evaluate("() => { const d = document.querySelector('details.advanced'); return !!(d && d.open); }"),
                        "technicalNameShown": ('LLM_CB_FAILURE_THRESHOLD' in body_txt),
                        "matchedGroup": pg.locator('[data-config-group="models_llm_guard"]').count(),
                    }
                    # clear + search human task name
                    search.fill("Когда отвечать")
                    pg.wait_for_timeout(500)
                    body2 = pg.locator('main').inner_text()
                    search_info["humanSearchFindsTask"] = ('Когда отвечать' in body2)
                    empty_el = pg.locator('[data-empty-search]')
                    search_info["falseEmptySearchVisible"] = (
                        empty_el.first.is_visible() if empty_el.count() else False)
                    # expand individual task technical details
                    search.fill("")
                    pg.wait_for_timeout(400)
                    det = pg.locator('[data-model-task-technical]').first
                    if det.count():
                        det.locator('summary').first.click()
                        pg.wait_for_timeout(250)
                        search_info["taskTechnicalShown"] = det.inner_text()
                    inter["ai_search"] = search_info
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"ai save/search: {e}")
                reset(base)
                # Role editor failed save (503): draft/input/dirty/editor stay,
                # inline error offers retry; retry succeeds after fault clears.
                try:
                    pg = ctx.new_page()
                    goto(pg, base, "#/ai/llm")
                    pg.wait_for_selector('[data-model-role-settings="answers"]', timeout=12000)
                    pg.wait_for_timeout(800)
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(500)
                    inp = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first
                    inp.fill("Несохранённая правка R05")
                    pg.wait_for_timeout(250)
                    fault(base, model_save_error=True)
                    pg.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                    pg.wait_for_timeout(1000)
                    shot(pg, shots, f"{args.tag}_ai_role_save_failure_1280.jpg")
                    fail_state = pg.evaluate("""() => {
                      const v = window.__adminbotVm || {};
                      const input = document.querySelector('[data-model-editors] [data-block="direct_main"] input[type="text"]');
                      const ed = document.querySelector('[data-model-editors] [data-block="direct"]');
                      const err = document.querySelector('[data-block-save-error]');
                      return {
                        inputValue: input ? input.value : null,
                        drafts: Object.assign({}, v.blockDrafts || {}),
                        dirtyBadges: document.querySelectorAll('[data-role-editor-dirty]').length,
                        editorVisible: !!(ed && ed.offsetParent !== null),
                        inlineError: err ? err.innerText.trim() : '',
                        toasts: (v.toasts || []).map(t => ({ text: t.text, kind: t.kind })),
                      };
                    }""")
                    fault(base, model_save_error=False)
                    pg.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                    pg.wait_for_timeout(1100)
                    retry_state = pg.evaluate("""() => {
                      const v = window.__adminbotVm || {};
                      const input = document.querySelector('[data-model-editors] [data-block="direct_main"] input[type="text"]');
                      return {
                        inputValue: input ? input.value : null,
                        dirtyBadges: document.querySelectorAll('[data-role-editor-dirty]').length,
                        inlineErrors: document.querySelectorAll('[data-block-save-error]').length,
                      };
                    }""")
                    pg.reload(wait_until="domcontentloaded")
                    wait_ready(pg)
                    pg.wait_for_timeout(600)
                    pg.locator('[data-model-role-settings="answers"]').click()
                    pg.wait_for_timeout(500)
                    saved_after_reload = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first.input_value()
                    inter["ai_role_save_failure"] = {
                        "failure": fail_state, "retry": retry_state,
                        "savedAfterReload": saved_after_reload,
                    }
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"ai role save failure: {e}")
                reset(base)
                # AI connections: edit modal focus/cancel, create/save/delete, secret DOM absence
                try:
                    pg = ctx.new_page()
                    pg.on("dialog", lambda d: d.accept())
                    goto(pg, base, "#/ai/llm")
                    pg.wait_for_selector('[data-model-connection-edit="1"]', timeout=12000)
                    pg.wait_for_timeout(800)
                    scroll_to_selector(pg, '[data-model-connections]')
                    pg.wait_for_timeout(1100)
                    shot(pg, shots, f"{args.tag}_ai_connections_1280.jpg")
                    info = {}
                    info["rowHeights"] = pg.locator('.model-connection-row').evaluate_all(
                        "els => els.map(e => Math.round(e.getBoundingClientRect().height))")
                    pg.locator('[data-model-connection-edit="1"]').click()
                    pg.wait_for_timeout(400)
                    shot(pg, shots, f"{args.tag}_ai_connection_edit_1280.jpg")
                    info["editModal"] = pg.evaluate("""() => {
                      const dl = document.querySelector('[data-model-connection-editor] [role="dialog"]');
                      const pwd = document.querySelector('[data-model-connection-key]');
                      const a = document.activeElement;
                      const all = document.querySelector('[data-model-connections]').innerText || '';
                      return {
                        inDom: !!dl,
                        focusInDialog: !!(dl && a && dl.contains(a)),
                        activeTag: a ? a.tagName : '',
                        passwordValueEmpty: pwd ? pwd.value === '' : null,
                        passwordType: pwd ? pwd.type : null,
                        secretLast4ShownOnly: all.indexOf('1111') >= 0 || all.indexOf('••') >= 0 || all.indexOf('Ключ настроен') >= 0,
                        role: dl ? dl.getAttribute('role') : null
                      };
                    }""")
                    pg.locator('[data-model-connection-cancel]').click()
                    pg.wait_for_timeout(300)
                    info["cancelFocus"] = pg.evaluate("() => { const a = document.activeElement; return { tag: a ? a.tagName : '', editId: a && a.getAttribute ? a.getAttribute('data-model-connection-edit') : null }; }")
                    # create a new connection, verify row, then delete
                    pg.locator('[data-model-connection-create]').click()
                    pg.wait_for_timeout(300)
                    pg.fill('[data-model-connection-name]', "R05 fixture connection")
                    pg.fill('[data-model-connection-base-url]', "https://r05.example/v1")
                    pg.fill('[data-model-connection-model]', "r05-model")
                    pg.fill('[data-model-connection-key]', "TEST-SIMULATED-KEY-R05")
                    pg.locator('[data-model-connection-save]').click()
                    pg.wait_for_timeout(1000)
                    info["createdRow"] = pg.locator('[data-model-connection]', has_text='R05 fixture connection').count()
                    dom_after_create = pg.locator('main').inner_text()
                    info["fakeKeyInDom"] = ('TEST-SIMULATED-KEY-R05' in dom_after_create)
                    info["createdUsage"] = pg.locator('[data-model-connection]', has_text='R05 fixture connection').inner_text() if info["createdRow"] else ''
                    # delete the created row
                    if info["createdRow"]:
                        pg.locator('[data-model-connection]', has_text='R05 fixture connection').locator('[data-model-connection-delete]').click()
                        pg.wait_for_timeout(900)
                    info["rowsAfterDelete"] = pg.locator('[data-model-connection]').count()
                    inter["ai_connections"] = info
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"ai connections: {e}")
                reset(base)
                # Modules empty search + attention filter + group/time/enabled-work text
                try:
                    pg = ctx.new_page()
                    goto(pg, base, "#/modules")
                    pg.wait_for_selector(".module-catalog", timeout=12000)
                    pg.wait_for_timeout(800)
                    info = {}
                    info["groupScopeCount"] = pg.locator('[data-module-group-scope]').count()
                    info["groupCheckedCount"] = pg.locator('[data-module-group-checked]').count()
                    info["workTexts"] = sorted(set(pg.locator('[data-module-work]').all_inner_texts()))
                    info["enabledTexts"] = sorted(set(pg.locator('[data-module-enabled]').all_inner_texts()))
                    pg.locator('.module-filter-btn', has_text='Требуют внимания').click()
                    pg.wait_for_timeout(450)
                    shot(pg, shots, f"{args.tag}_modules_attention_1280.jpg")
                    info["attentionCards"] = pg.locator('.module-card').count()
                    info["attentionTitles"] = pg.locator('.module-card .module-title').all_inner_texts()
                    info["attentionWork"] = pg.locator('[data-module-work]').all_inner_texts()
                    pg.fill(".module-search", "zzzzzz")
                    pg.wait_for_timeout(450)
                    shot(pg, shots, f"{args.tag}_modules_empty_1280.jpg")
                    info["emptyText"] = pg.locator('[data-module-empty]').inner_text() if pg.locator('[data-module-empty]').count() else ''
                    info["emptyClearVisible"] = pg.locator('[data-module-clear-search]').count()
                    inter["modules"] = info
                    pg.close()
                except Exception as e:
                    raw["errors"].append(f"modules interactions: {e}")
                reset(base)
                # AI error save path
                fault(base, model_save_error=True)
                try:
                    pg2 = ctx.new_page()
                    goto(pg2, base, "#/ai/llm")
                    pg2.wait_for_selector("[data-model-connection-edit=\"1\"]", timeout=12000)
                    pg2.locator('[data-model-connection-edit="1"]').click()
                    pg2.wait_for_timeout(300)
                    pg2.fill('[data-model-connection-name]', "Ошибка сохранения")
                    pg2.locator('[data-model-connection-save]').click()
                    pg2.wait_for_timeout(800)
                    shot(pg2, shots, f"{args.tag}_ai_save_error_1280.jpg")
                    inter["ai_save_error"] = {
                        "errorShown": pg2.locator('[data-model-connection-error]').inner_text()
                        if pg2.locator('[data-model-connection-error]').count() else '',
                        "modalStillOpen": pg2.locator('[data-model-connection-editor]').count() > 0,
                        "draftName": pg2.locator('[data-model-connection-name]').input_value(),
                    }
                    pg2.close()
                except Exception as e:
                    raw["errors"].append(f"ai save error: {e}")
                reset(base)
                # Limited role: analytics entry explains closed access, RBAC intact.
                try:
                    lctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                               device_scale_factor=1)
                    lctx.add_cookies([{"name": "fixture_role", "value": "limited", "url": base}])
                    pg3 = lctx.new_page()
                    goto(pg3, base, "#/")
                    pg3.wait_for_selector(".nc-home-summary", timeout=12000)
                    pg3.wait_for_timeout(900)
                    scroll_to_selector(pg3, "[data-analytics-entry]")
                    shot(pg3, shots, f"{args.tag}_analytics_denied_1280.jpg")
                    denied_before = pg3.locator('[data-analytics-denied]').count()
                    pg3.locator('[data-analytics-entry]').click()
                    pg3.wait_for_timeout(450)
                    inter["analytics_denied"] = {
                        "isGlobalAdmin": pg3.evaluate("() => !!(window.__adminbotVm && window.__adminbotVm.isGlobalAdmin)"),
                        "deniedState": denied_before,
                        "deniedText": pg3.locator('[data-analytics-denied]').inner_text() if denied_before else '',
                        "navigated": pg3.evaluate("() => location.hash"),
                        "toast": pg3.evaluate("() => { const t = document.querySelector('.toast, [data-toast]'); return t ? t.innerText : ''; }"),
                    }
                    pg3.close()
                    lctx.close()
                except Exception as e:
                    raw["errors"].append(f"limited analytics: {e}")
                reset(base)
                inter["pageerrors"] = errs
                raw["interactions"] = inter
                ctx.close()

            # Decrypt coverage: newly added blocks participate in the route
            # composition; polling/counter refresh after it settles must not
            # replay Decrypt. Fresh isolated page per route. Coverage is
            # recorded from the real NeuralScene composition targets (the
            # short-lived overlay itself can finish between probes).
            if not args.skip_interactions:
                decrypt = {}
                for route, expected in [
                    ("#/", [".nc-home-summary", ".nc-home-brain-frame",
                            ".nc-quick-links", ".nc-models", "[data-status-health]"]),
                    ("#/ai/llm", [".model-role-grid", ".model-role-card",
                                  "[data-model-connections]"]),
                    ("#/modules", [".module-catalog", ".module-card", ".module-group"]),
                ]:
                    reset(base)
                    try:
                        dctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                                   device_scale_factor=1)
                        pg = dctx.new_page()
                        init = """
                        window.__r05DecryptExpected = __EXPECTED__;
                        window.__r05Decrypt = { comps: [], reveals: [], covered: {}, errors: [] };
                        window.__r05DecryptExpected.forEach(function(s){
                          window.__r05Decrypt.covered[s] = false;
                        });
                        (function(){
                          var _ns;
                          function wrapScene(sc){
                            if (!sc || sc.__r05Wrapped) return;
                            sc.__r05Wrapped = true;
                            var ocp = sc._revealComposition;
                            if (typeof ocp === 'function') {
                              sc._revealComposition = function(targets, root, opts, base) {
                                var ret;
                                try {
                                  var list = targets || [];
                                  var info = {
                                    t: Date.now(),
                                    targets: list.map(function(el){ return {
                                      tag: el.tagName || '',
                                      cls: String(el.className || '').slice(0, 120),
                                      id: el.id || ''
                                    }; }),
                                    ret: false
                                  };
                                  ret = ocp.apply(this, arguments);
                                  info.ret = !!ret;
                                  window.__r05Decrypt.comps.push(info);
                                  window.__r05DecryptExpected.forEach(function(sel){
                                    var hit = list.some(function(el){
                                      try { return !!(el.matches(sel) ||
                                        (el.querySelector && el.querySelector(sel)) ||
                                        (el.closest && el.closest(sel))); }
                                      catch (e) { return false; }
                                    });
                                    if (hit) window.__r05Decrypt.covered[sel] = true;
                                  });
                                } catch (e) {
                                  window.__r05Decrypt.errors.push(String(e));
                                  if (!ret) ret = ocp.apply(this, arguments);
                                }
                                return ret;
                              };
                            }
                            var orv = sc.reveal;
                            if (typeof orv === 'function') {
                              sc.reveal = function(el, opts) {
                                try {
                                  window.__r05Decrypt.reveals.push({
                                    t: Date.now(),
                                    cls: String(el && el.className || '').slice(0, 80),
                                    section: !!(opts && opts.section)
                                  });
                                } catch (e) {}
                                return orv.apply(this, arguments);
                              };
                            }
                          }
                          Object.defineProperty(window, 'NeuralScene', {
                            configurable: true,
                            get: function(){ return _ns; },
                            set: function(v){
                              _ns = v;
                              if (v && typeof v.create === 'function' && !v.__r05WrappedCreate) {
                                v.__r05WrappedCreate = true;
                                var oc = v.create;
                                v.create = function(){
                                  var sc = oc.apply(this, arguments);
                                  wrapScene(sc);
                                  return sc;
                                };
                              }
                            }
                          });
                        })();
                        """.replace("__EXPECTED__", json.dumps(expected))
                        pg.add_init_script(init)
                        pg.goto(base + "/web/" + route, wait_until="domcontentloaded")
                        for _ in range(80):
                            snap = pg.evaluate("""() => {
                              const sc = window.NeuralScene && window.NeuralScene.current;
                              const log = window.__r05Decrypt || {};
                              return {
                                appReady: document.body.classList.contains('app-ready'),
                                scene: !!sc,
                                comps: (log.comps || []).length,
                                reveals: (log.reveals || []).length,
                                items: sc && sc.vendor && sc.vendor.revealItems
                                  ? sc.vendor.revealItems.length : 0,
                                overlays: document.querySelectorAll('.nc-decrypt-overlay').length
                              };
                            }""")
                            if snap.get("appReady") and snap.get("scene") and \
                                    snap.get("comps", 0) > 0 and snap.get("items") == 0 and \
                                    snap.get("overlays") == 0:
                                break
                            pg.wait_for_timeout(100)
                        pg.wait_for_timeout(500)
                        log = pg.evaluate("""() => {
                          const log = window.__r05Decrypt || { comps: [], reveals: [], covered: {} };
                          const sc = window.NeuralScene && window.NeuralScene.current;
                          return {
                            comps: log.comps || [],
                            reveals: log.reveals || [],
                            covered: log.covered || {},
                            errors: log.errors || [],
                            epoch: sc && sc.vendor ? (sc.vendor.routeEpoch || 0) : 0,
                            items: sc && sc.vendor && sc.vendor.revealItems
                              ? sc.vendor.revealItems.length : 0,
                            overlays: document.querySelectorAll('.nc-decrypt-overlay').length
                          };
                        }""")
                        before = {
                            "epoch": log.get("epoch"),
                            "items": log.get("items"),
                            "overlays": log.get("overlays"),
                            "comps": len(log.get("comps") or []),
                            "reveals": len(log.get("reveals") or []),
                        }
                        if route == "#/":
                            try:
                                pg.locator('.nc-home-summary button', has_text='Обновить').first.click()
                            except Exception:
                                pass
                        elif route == "#/ai/llm":
                            try:
                                pg.locator('[data-model-center-refresh]').first.click()
                            except Exception:
                                pass
                        # Modules has no periodic counter; verify idle stability
                        # (search/filter changes are user actions, not a counter
                        # refresh, so they are not used as the no-restart probe).
                        pg.wait_for_timeout(1300)
                        after = pg.evaluate("""() => {
                          const log = window.__r05Decrypt || { comps: [], reveals: [] };
                          const sc = window.NeuralScene && window.NeuralScene.current;
                          return {
                            epoch: sc && sc.vendor ? (sc.vendor.routeEpoch || 0) : 0,
                            items: sc && sc.vendor && sc.vendor.revealItems
                              ? sc.vendor.revealItems.length : 0,
                            overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                            comps: (log.comps || []).length,
                            reveals: (log.reveals || []).length
                          };
                        }""")
                        comps = log.get("comps") or []
                        seen = []
                        for c in comps:
                            for t in (c.get("targets") or []):
                                seen.append(t)
                        cov = log.get("covered") or {}
                        decrypt[route] = {
                            "revealCalls": len(log.get("reveals") or []),
                            "compositions": len(comps),
                            "compositionTargets": len(seen),
                            "targetClasses": [t.get("cls") for t in seen][:28],
                            "expectedCovered": {k: bool(cov.get(k)) for k in expected},
                            "instrumentationErrors": log.get("errors") or [],
                            "epoch": log.get("epoch"),
                            "beforeRefresh": before,
                            "afterRefresh": after,
                            "noRestart": (before.get("epoch") == after.get("epoch")
                                          and after.get("items") == 0
                                          and after.get("overlays") == 0
                                          and after.get("comps") == before.get("comps")
                                          and after.get("reveals") == before.get("reveals")),
                        }
                        pg.close()
                        dctx.close()
                    except Exception as e:
                        raw["errors"].append(f"decrypt {route}: {e}")
                raw["decrypt"] = decrypt

            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    raw["finished_at"] = datetime.now(timezone.utc).isoformat()
    target = rawdir / f"capture_{args.tag}.json"
    target.write_text(json.dumps(raw, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(json.dumps({"ok": True, "tag": args.tag, "errors": raw["errors"],
                      "json": str(target)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
