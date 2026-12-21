#!/usr/bin/env python3
"""R05-UX blocker verification probe (independent geometry for B1/B2/B3 and
nonblocking search/duration copy).

Serves real web/ files from --root (base or candidate) through the synthetic
loopback fixture. No production/Telegram/secrets.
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
FIXTURE = SCRIPTS / "fixture_server.py"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]

MODEL_WIDTHS = [
    (360, 740, True), (390, 844, True), (600, 800, True),
    (768, 1024, True), (860, 900, True), (1024, 900, False),
    (1280, 900, False), (1920, 1080, False),
]
MODULE_WIDTHS = [
    (360, 740, True), (390, 844, True), (768, 1024, True),
    (1280, 900, False), (1920, 1080, False),
]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def post(base: str, path: str, payload=None):
    data = json.dumps(payload or {}).encode()
    req = urllib.request.Request(base + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or "{}")


def reset(base: str):
    return post(base, "/__test/reset", {})


def fault(base: str, **kw):
    return post(base, "/__test/fault", kw)


def goto(pg, base, route, wait_ms=900):
    pg.goto(base + "/web/" + route, wait_until="domcontentloaded")
    pg.wait_for_function(
        "() => document.body.classList.contains('app-ready') && "
        "document.querySelector('.app-shell')",
        timeout=20000)
    pg.wait_for_timeout(wait_ms)


def shot(pg, shots: pathlib.Path, name: str):
    shots.mkdir(parents=True, exist_ok=True)
    pg.screenshot(path=str(shots / name), type="jpeg", quality=78,
                  full_page=False)


MODEL_MEASURE = r"""() => {
  const card = document.querySelector('.nc-models');
  if (!card) return { error: 'no .nc-models' };
  const head = card.querySelector('.nc-llm-row--head');
  const headSpans = head ? [...head.querySelectorAll('span')].map(e => {
    const r = e.getBoundingClientRect();
    return { text: e.innerText.trim(), x: Math.round(r.x),
             y: Math.round(r.y), right: Math.round(r.right),
             w: Math.round(r.width) };
  }) : [];
  const rows = [...card.querySelectorAll('.nc-llm-row:not(.nc-llm-row--head)')];
  const outRows = rows.map(row => {
    const rr = row.getBoundingClientRect();
    const cells = [...row.querySelectorAll('[role=cell]')].map(c => {
      const cr = c.getBoundingClientRect();
      const before = getComputedStyle(c, '::before');
      const copy = c.querySelector('[data-copy-model]');
      const modelText = c.querySelector('.nc-llm-row__model-text');
      const br = copy ? copy.getBoundingClientRect() : null;
      const mt = modelText ? modelText.getBoundingClientRect() : null;
      return {
        label: c.getAttribute('data-label') || '', text: (c.innerText || '').trim().slice(0, 80),
        x: Math.round(cr.x), y: Math.round(cr.y), w: Math.round(cr.width),
        h: Math.round(cr.height), right: Math.round(cr.right),
        bottom: Math.round(cr.bottom),
        before: before.content,
        beforeDisplay: before.display,
        copy: br ? { x: Math.round(br.x), right: Math.round(br.right),
                     w: Math.round(br.width), h: Math.round(br.height) } : null,
        modelText: mt ? { x: Math.round(mt.x), right: Math.round(mt.right),
                          w: Math.round(mt.width), h: Math.round(mt.height),
                          scrollW: modelText.scrollWidth,
                          clientW: modelText.clientWidth } : null,
      };
    });
    return {
      h: Math.round(rr.height), x: Math.round(rr.x), right: Math.round(rr.right),
      w: Math.round(rr.width), y: Math.round(rr.y), scrollW: row.scrollWidth,
      clientW: row.clientWidth, cells,
    };
  });
  const cr = card.getBoundingClientRect();
  const main = document.querySelector('.scroll-area');
  const small = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walk.nextNode())) {
    const t = (n.textContent || '').trim();
    if (!t) continue;
    const el = n.parentElement;
    if (!el) continue;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.closest('[aria-hidden="true"]')) continue;
    const fs = parseFloat(cs.fontSize || '0');
    if (fs > 0 && fs < 11.9) { small.push({ t: t.slice(0, 40), fs: fs }); if (small.length >= 8) break; }
  }
  const avail = document.querySelector('.nc-availability__title');
  return {
    headVisible: !!(head && head.getBoundingClientRect().height > 0 &&
                    getComputedStyle(head).display !== 'none'),
    headSpans,
    rows: outRows,
    card: { x: Math.round(cr.x), right: Math.round(cr.right), w: Math.round(cr.width) },
    docOverflow: Math.max(0, Math.max(document.documentElement.scrollWidth,
      document.body.scrollWidth) - window.innerWidth),
    mainOverflow: main ? Math.max(0, main.scrollWidth - main.clientWidth) : 0,
    smallFonts: small,
    availTitle: avail ? avail.innerText.trim() : '',
  };
}"""


def evaluate_model_measure(m):
    if m.get("error"):
        return False, [m["error"]]
    issues = []
    if m.get("docOverflow", 0) > 0 or m.get("mainOverflow", 0) > 0:
        issues.append("overflow")
    if m.get("smallFonts"):
        issues.append("small_fonts")
    rows = m.get("rows") or []
    if len(rows) < 3:
        issues.append("missing_rows")
    table_mode = m.get("headVisible")
    for i, row in enumerate(rows):
        cells = row.get("cells") or []
        if len(cells) != 4:
            issues.append(f"row{i}:cells={len(cells)}")
            continue
        # every cell and its content stay inside the row/card
        for c in cells:
            if c["right"] > row["right"] + 1 or c["x"] < row["x"] - 1:
                issues.append(f"row{i}:cell_outside:{c['label']}")
            if c["copy"] and c["copy"]["right"] > row["right"] + 1:
                issues.append(f"row{i}:copy_outside")
            if c["modelText"] and (c["modelText"]["scrollW"] > c["modelText"]["clientW"] + 1):
                issues.append(f"row{i}:model_scroll")
        if row.get("scrollW", 0) > row.get("clientW", 0) + 1:
            issues.append(f"row{i}:row_scroll")
        if table_mode:
            xs = [c["x"] for c in cells]
            if not (xs[0] < xs[1] < xs[2] < xs[3]):
                issues.append(f"row{i}:columns_order:{xs}")
            ys = [c["y"] for c in cells]
            if max(ys) - min(ys) > 4:
                issues.append(f"row{i}:columns_y:{ys}")
            if i == 0:
                hs = m.get("headSpans") or []
                if len(hs) == 4:
                    for j in range(3):
                        if abs(hs[j]["x"] - cells[j]["x"]) > 3:
                            issues.append(f"head{ j }:x={hs[j]['x']}!={cells[j]['x']}")
                    if abs(hs[3]["right"] - cells[3]["right"]) > 3:
                        issues.append(f"head3:right={hs[3]['right']}!={cells[3]['right']}")
                else:
                    issues.append("head_spans")
        else:
            # labeled single-column rows: every cell left-aligned at same x,
            # labels rendered, ordered vertically
            xs = [c["x"] for c in cells]
            if max(xs) - min(xs) > 1:
                issues.append(f"row{i}:labeled_not_single_col:{xs}")
            ys = [c["y"] for c in cells]
            if not all(ys[k] < ys[k + 1] for k in range(len(ys) - 1)):
                issues.append(f"row{i}:labeled_order:{ys}")
            for c in cells:
                if c.get("beforeDisplay") == "none" or c.get("before") in (None, "", "none", "normal"):
                    issues.append(f"row{i}:no_label:{c['label']}")
        if row["h"] > 260 and not table_mode:
            # labeled rows wrap long values; this guards against a broken
            # multi-column squeeze without rejecting a legitimate long wrap.
            if row["h"] > 420:
                issues.append(f"row{i}:too_tall:{row['h']}")
    if table_mode and not m.get("headVisible"):
        issues.append("head_hidden_in_table")
    if not table_mode:
        # header must be hidden in labeled mode
        if m.get("headVisible"):
            issues.append("head_visible_in_labeled")
    return (len(issues) == 0), issues


MODULE_MEASURE = r"""() => {
  const cards = [...document.querySelectorAll('.module-card')];
  const cardRects = cards.map(c => {
    const r = c.getBoundingClientRect();
    return { id: c.dataset.mod, l: r.left, t: r.top, r: r.right, b: r.bottom,
             w: r.width, h: r.height };
  });
  const out = [];
  function overlap(a, b) {
    const ix = Math.max(0, Math.min(a.r, b.r) - Math.max(a.l, b.l));
    const iy = Math.max(0, Math.min(a.b, b.b) - Math.max(a.t, b.t));
    return ix * iy;
  }
  for (const c of cards) {
    const cr = c.getBoundingClientRect();
    const row = c.querySelector('.module-control-row');
    const tri = c.querySelector('.module-tristate');
    const toggle = c.querySelector('.module-toggle');
    const rr = row ? row.getBoundingClientRect() : null;
    const tr = tri ? tri.getBoundingClientRect() : null;
    const tgl = toggle ? toggle.getBoundingClientRect() : null;
    const btns = tri ? [...tri.querySelectorAll('button')].map(b => {
      const br = b.getBoundingClientRect();
      const cs = getComputedStyle(b);
      return {
        text: b.innerText.trim(), l: br.left, t: br.top, r: br.right, b: br.bottom,
        w: br.width, h: br.height, scrollW: b.scrollWidth, clientW: b.clientWidth,
        fontSize: parseFloat(cs.fontSize || '0'),
      };
    }) : [];
    const labels = row ? [...row.querySelectorAll('.module-control-row__label')].map(e => {
      const lr = e.getBoundingClientRect();
      const cs = getComputedStyle(e);
      return { text: e.innerText.trim(), w: lr.width, h: lr.height,
               fontSize: parseFloat(cs.fontSize || '0') };
    }) : [];
    const btnOverlaps = [];
    for (let i = 0; i < btns.length; i++) for (let j = i + 1; j < btns.length; j++) {
      if (overlap(btns[i], btns[j]) > 1) btnOverlaps.push([i, j]);
    }
    const cardOverlaps = [];
    cardRects.forEach((o, oi) => {
      if (o.id !== c.dataset.mod && o.t < cr.bottom - 1 && o.b > cr.top + 1) {
        if (overlap(o, {l: cr.left, t: cr.top, r: cr.right, b: cr.bottom}) > 1) {
          cardOverlaps.push(o.id);
        }
      }
    });
    out.push({
      id: c.dataset.mod,
      card: { l: Math.round(cr.left), r: Math.round(cr.right),
              t: Math.round(cr.top), b: Math.round(cr.bottom),
              w: Math.round(cr.width), h: Math.round(cr.height) },
      row: rr ? { l: Math.round(rr.left), r: Math.round(rr.right),
                  w: Math.round(rr.width), h: Math.round(rr.height),
                  scrollW: row.scrollWidth, clientW: row.clientWidth } : null,
      tri: tr ? { l: Math.round(tr.left), r: Math.round(tr.right),
                  t: Math.round(tr.top), b: Math.round(tr.bottom),
                  w: Math.round(tr.width), h: Math.round(tr.height),
                  scrollW: tri.scrollWidth, clientW: tri.clientWidth } : null,
      btns, labels, btnOverlaps, cardOverlaps,
      toggle: tgl ? { w: Math.round(tgl.width), h: Math.round(tgl.height) } : null,
      controlStyle: row ? { flexDir: getComputedStyle(row).flexDirection,
        flexWrap: getComputedStyle(row).flexWrap } : null,
    });
  }
  let small = 0;
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walk.nextNode())) {
    const t = (n.textContent || '').trim();
    if (!t) continue;
    const el = n.parentElement;
    if (!el || el.closest('[aria-hidden="true"]')) continue;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (parseFloat(cs.fontSize || '0') < 11.9) small += 1;
  }
  const main = document.querySelector('.scroll-area');
  return {
    cards: out,
    docOverflow: Math.max(0, Math.max(document.documentElement.scrollWidth,
      document.body.scrollWidth) - window.innerWidth),
    mainOverflow: main ? Math.max(0, main.scrollWidth - main.clientWidth) : 0,
    smallFontCount: small,
    scopeText: (document.querySelector('[data-nav-scope] .scope-trigger') || {}).innerText || '',
    cardCount: cards.length,
  };
}"""


def evaluate_module_measure(m, touch):
    issues = []
    if m.get("docOverflow", 0) > 0 or m.get("mainOverflow", 0) > 0:
        issues.append("overflow")
    if m.get("smallFontCount", 0) > 0:
        issues.append("small_fonts")
    if m.get("cardCount", 0) < 1:
        issues.append("no_cards")
    for c in m.get("cards", []):
        cr = c["card"]
        if c.get("cardOverlaps"):
            issues.append(f"{c['id']}:card_overlap:{c['cardOverlaps']}")
        row = c.get("row")
        if not row:
            continue
        if row["l"] < cr["l"] - 1 or row["r"] > cr["r"] + 1:
            issues.append(f"{c['id']}:row_outside_card")
        if row["scrollW"] > row["clientW"] + 1:
            issues.append(f"{c['id']}:row_scroll:{row['scrollW']}>{row['clientW']}")
        for lb in c.get("labels", []):
            if lb.get("fontSize", 0) and lb["fontSize"] < 11.9:
                issues.append(f"{c['id']}:label_font:{lb['fontSize']}")
        tri = c.get("tri")
        if tri:
            if tri["l"] < cr["l"] - 1 or tri["r"] > cr["r"] + 1:
                issues.append(f"{c['id']}:tri_outside_card")
            if tri["scrollW"] > tri["clientW"] + 1:
                issues.append(f"{c['id']}:tri_scroll:{tri['scrollW']}>{tri['clientW']}")
            if tri["l"] < row["l"] - 1 or tri["r"] > row["r"] + 1:
                issues.append(f"{c['id']}:tri_outside_row")
            if c.get("btnOverlaps"):
                issues.append(f"{c['id']}:btn_overlap:{c['btnOverlaps']}")
            for bi, b in enumerate(c.get("btns", [])):
                if b["l"] < cr["l"] - 1 or b["r"] > cr["r"] + 1:
                    issues.append(f"{c['id']}:btn{bi}_outside_card")
                if b["t"] < cr["t"] - 1 or b["b"] > cr["b"] + 1:
                    issues.append(f"{c['id']}:btn{bi}_vert_outside_card")
                if b["l"] < tri["l"] - 1 or b["r"] > tri["r"] + 1:
                    issues.append(f"{c['id']}:btn{bi}_outside_tri")
                if b["scrollW"] > b["clientW"] + 1:
                    issues.append(f"{c['id']}:btn{bi}_text_clip")
                if b["fontSize"] < 11.9:
                    issues.append(f"{c['id']}:btn{bi}_font:{b['fontSize']}")
                if touch and b["h"] < 43.5:
                    issues.append(f"{c['id']}:btn{bi}_touch_h:{b['h']}")
        else:
            # global toggle/label row: keep label/toggle inside the card and
            # row height usable on touch
            if touch and row["h"] < 43.5:
                issues.append(f"{c['id']}:global_row_h:{row['h']}")
    return (len(issues) == 0), issues


SAVE_MEASURE = r"""() => {
  const v = window.__adminbotVm || {};
  const input = document.querySelector('[data-model-editors] [data-block="direct_main"] input[type="text"]');
  const ed = document.querySelector('[data-model-editors] [data-block="direct"]');
  const err = document.querySelector('[data-block-save-error]');
  const toastEl = document.querySelector('.toast, [data-toast]');
  return {
    inputValue: input ? input.value : null,
    drafts: Object.assign({}, v.blockDrafts || {}),
    dirtyBadges: document.querySelectorAll('[data-role-editor-dirty]').length,
    editorVisible: !!(ed && ed.offsetParent !== null),
    inlineErrorCount: document.querySelectorAll('[data-block-save-error]').length,
    inlineErrorText: err ? err.innerText.trim() : '',
    toastText: toastEl ? toastEl.innerText.trim() : '',
    toasts: (v.toasts || []).map(t => ({ text: t.text, kind: t.kind })),
    saveError: Object.assign({}, v.blockSaveError || {}),
  };
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="after")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parents[5]))
    ap.add_argument("--outdir", default=str(EVIDENCE))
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
           "root": str(pathlib.Path(args.root).resolve()), "errors": [],
           "models": {}, "modules": {}, "save_failure": {}, "search": {}}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                        headless=True, args=ARGS)
            # A) Status model table across widths
            for w, h, touch in MODEL_WIDTHS:
                reset(base)
                try:
                    ctx = browser.new_context(
                        viewport={"width": w, "height": h}, device_scale_factor=1,
                        is_mobile=touch, has_touch=touch, ignore_https_errors=True)
                    pg = ctx.new_page()
                    errs = []
                    pg.on("pageerror", lambda e: errs.append(str(e)))
                    goto(pg, base, "#/", 1200)
                    pg.wait_for_selector(".nc-models", timeout=12000)
                    pg.locator(".nc-models").scroll_into_view_if_needed()
                    pg.wait_for_timeout(450)
                    shot(pg, shots, f"{args.tag}_models_{w}.jpg")
                    m = pg.evaluate(MODEL_MEASURE)
                    ok, issues = evaluate_model_measure(m)
                    m["pass"] = ok
                    m["issues"] = issues
                    m["pageerrors"] = errs
                    raw["models"][str(w)] = m
                    pg.close()
                    ctx.close()
                except Exception as e:
                    raw["errors"].append(f"models {w}: {e}")
            # B) Modules global + chat scope across widths
            for w, h, touch in MODULE_WIDTHS:
                reset(base)
                entry = {}
                try:
                    ctx = browser.new_context(
                        viewport={"width": w, "height": h}, device_scale_factor=1,
                        is_mobile=touch, has_touch=touch, ignore_https_errors=True)
                    pg = ctx.new_page()
                    errs = []
                    pg.on("pageerror", lambda e: errs.append(str(e)))
                    goto(pg, base, "#/modules", 1100)
                    pg.wait_for_selector(".module-catalog", timeout=12000)
                    glob = pg.evaluate(MODULE_MEASURE)
                    gok, gissues = evaluate_module_measure(glob, touch)
                    glob["pass"] = gok
                    glob["issues"] = gissues
                    entry["global"] = glob
                    if w == 1280:
                        shot(pg, shots, f"{args.tag}_modules_global_{w}.jpg")
                    # switch to the canonical test chat through the real UI
                    pg.locator('[data-nav-scope] .scope-trigger').click()
                    pg.wait_for_timeout(300)
                    pg.locator('#scope-panel .scope-option', has_text="Тестовая").click()
                    pg.wait_for_timeout(1200)
                    pg.evaluate("() => { const m = document.querySelector('.scroll-area'); if (m) m.scrollTop = 0; }")
                    pg.wait_for_timeout(250)
                    shot(pg, shots, f"{args.tag}_modules_chat_{w}.jpg")
                    chat = pg.evaluate(MODULE_MEASURE)
                    cok, cissues = evaluate_module_measure(chat, touch)
                    chat["pass"] = cok
                    chat["issues"] = cissues
                    chat["pageerrors"] = errs
                    entry["chat"] = chat
                    raw["modules"][str(w)] = entry
                    pg.close()
                    ctx.close()
                except Exception as e:
                    raw["errors"].append(f"modules {w}: {e}")
            # C) Role editor failed save preserves draft / retry succeeds
            reset(base)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                          device_scale_factor=1)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                goto(pg, base, "#/ai/llm", 1100)
                pg.wait_for_selector('[data-model-role-settings="answers"]', timeout=12000)
                pg.locator('[data-model-role-settings="answers"]').click()
                pg.wait_for_timeout(600)
                inp = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first
                inp.fill("Несохранённая правка R05")
                pg.wait_for_timeout(250)
                fault(base, model_save_error=True)
                pg.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                pg.wait_for_timeout(1000)
                shot(pg, shots, f"{args.tag}_ai_save_failure_1280.jpg")
                fail = pg.evaluate(SAVE_MEASURE)
                # retry after fault clears
                fault(base, model_save_error=False)
                pg.locator('[data-model-editors] [data-block="direct_main"] button', has_text='Сохранить').first.click()
                pg.wait_for_timeout(1200)
                retry = pg.evaluate(SAVE_MEASURE)
                pg.reload(wait_until="domcontentloaded")
                pg.wait_for_function("() => document.body.classList.contains('app-ready')",
                                     timeout=20000)
                pg.wait_for_timeout(800)
                pg.locator('[data-model-role-settings="answers"]').click()
                pg.wait_for_timeout(500)
                reloaded_val = pg.locator('[data-model-editors] [data-block="direct_main"] input[type="text"]').first.input_value()
                pass_fail = (
                    fail.get("inputValue") == "Несохранённая правка R05"
                    and fail.get("drafts", {}).get("models.llm_display_name") == "Несохранённая правка R05"
                    and fail.get("dirtyBadges", 0) > 0
                    and fail.get("editorVisible") is True
                    and fail.get("inlineErrorCount", 0) > 0
                    and "не сохранено" in (fail.get("inlineErrorText") or "")
                )
                pass_retry = (reloaded_val == "Несохранённая правка R05"
                              and retry.get("inputValue") == "Несохранённая правка R05"
                              and retry.get("dirtyBadges", 0) == 0
                              and retry.get("inlineErrorCount", 0) == 0)
                raw["save_failure"] = {
                    "failure": fail, "retry": retry, "savedAfterReload": reloaded_val,
                    "passFailurePreserved": pass_fail, "passRetryPersisted": pass_retry,
                    "pageerrors": errs,
                }
                pg.close()
                ctx.close()
            except Exception as e:
                raw["errors"].append(f"save failure: {e}")
            # D) Human-name search should not show false empty card; unmatched search still does
            reset(base)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                          device_scale_factor=1)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                goto(pg, base, "#/ai/llm", 1100)
                pg.fill('[data-model-center-search] input', "Когда отвечать")
                pg.wait_for_timeout(600)
                shot(pg, shots, f"{args.tag}_ai_search_human_1280.jpg")
                human = pg.evaluate("""() => {
                  const empty = document.querySelector('[data-empty-search]');
                  const er = empty ? empty.getBoundingClientRect() : null;
                  const task = [...document.querySelectorAll('.model-task-row')]
                    .filter(e => e.innerText.includes('Когда отвечать') && e.offsetParent !== null);
                  return {
                    emptyVisible: !!(er && er.width > 0 && er.height > 0 &&
                      getComputedStyle(empty).display !== 'none'),
                    emptyText: empty ? empty.innerText.trim() : '',
                    taskVisible: task.length,
                  };
                }""")
                pg.fill('[data-model-center-search] input', "zzzzzz")
                pg.wait_for_timeout(600)
                unmatched = pg.evaluate("""() => {
                  const empty = document.querySelector('[data-empty-search]');
                  const er = empty ? empty.getBoundingClientRect() : null;
                  return { emptyVisible: !!(er && er.width > 0 && er.height > 0 &&
                    getComputedStyle(empty).display !== 'none'),
                    text: empty ? empty.innerText.trim() : '' };
                }""")
                raw["search"] = {
                    "human": human, "unmatched": unmatched,
                    "pass": (human.get("taskVisible", 0) > 0
                             and human.get("emptyVisible") is False
                             and unmatched.get("emptyVisible") is True),
                    "pageerrors": errs,
                }
                pg.close()
                ctx.close()
            except Exception as e:
                raw["errors"].append(f"search: {e}")
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    raw["finished_at"] = datetime.now(timezone.utc).isoformat()
    target = rawdir / f"blockers_{args.tag}.json"
    target.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": not raw["errors"], "tag": args.tag,
                      "errors": raw["errors"], "json": str(target)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
