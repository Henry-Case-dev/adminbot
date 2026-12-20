#!/usr/bin/env python3
"""R04-02 (ADMIN-UI-R2-CORRECTIVE-04) heartbeat rendered evidence probe.

Runs the real worktree web/ through the existing loopback R03 fixture
(fixture_server.py --root <worktree>) in headless Chromium/SwiftShader, no
production/Telegram/network. Records checks + raw JSON, screenshots and
sequential frames for:
  - wide/compact geometry, measured inner width + loaded font cell metrics;
  - widths 320/360/390/412/768/1024/1366/1440/1600 + transitions around
    640/1024/1432, resize without reload;
  - values 0/7/10/44/51/88/99/100/missing + stale/unavailable/critical/
    disabled causes; tooltip exact CPU/time + smoothed load + decorative note;
  - sequential frames over 3 sweep passes in both layouts;
  - emulated background/visibility pause-resume (headless limitation noted);
  - font glyph advance equality and fractional-DPR joint pixel check.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import struct
import subprocess
import sys
import time
import urllib.request
import zlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[5]
EV = ROOT / "plans/features/r04-02/evidence"
FIXTURE = ROOT / "plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py"
PORT = 9531
BASE = f"http://127.0.0.1:{PORT}/web/"
API = f"http://127.0.0.1:{PORT}"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]

CHECKS: list[dict] = []
FAILURES: list[dict] = []


def check(cond, msg, detail=None):
    rec = {"ok": bool(cond), "msg": msg}
    if detail is not None:
        rec["detail"] = detail
    CHECKS.append(rec)
    if not cond:
        FAILURES.append(rec)


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode()
    except Exception as e:
        return str(e)


def reset():
    return post("/__test/reset", {})


def fault(**kw):
    return post("/__test/fault", kw)


def git_out(*args):
    try:
        return subprocess.check_output(["git", *args], cwd=str(ROOT), text=True).strip()
    except Exception as e:
        return "ERROR: " + str(e)


def sha256_file(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def shot(page, name, locator=None, quality=78):
    path = EV / "shots" / name
    if locator is not None:
        locator.screenshot(path=str(path), type="jpeg", quality=quality)
    else:
        page.screenshot(path=str(path), type="jpeg", quality=quality)
    return str(path.relative_to(EV))


def frame_shot(page, name, locator, quality=75):
    path = EV / "frames" / name
    locator.screenshot(path=str(path), type="jpeg", quality=quality)
    return str(path.relative_to(EV))


def boot(page, wait_ms=2200):
    page.goto(BASE + "#/", wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=30000)
    page.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
    try:
        page.wait_for_function("""() => {
          const sc = window.NeuralScene && window.NeuralScene.current;
          return document.querySelectorAll('.nc-vendor-overlay.nc-decrypt-overlay').length === 0 &&
            (!sc || !sc.vendor || sc.vendor.revealItems.length === 0);
        }""", timeout=9000)
    except Exception:
        pass
    page.evaluate("() => document.fonts && document.fonts.ready")
    page.wait_for_timeout(wait_ms)


def ensure_heartbeat_in_view(page):
    page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
    page.wait_for_timeout(350)


def click_refresh(page):
    btn = page.locator('.nc-home-summary__actions button').first
    if btn.count():
        try:
            btn.scroll_into_view_if_needed()
            btn.click()
            page.wait_for_timeout(850)
            return "button"
        except Exception:
            pass
    page.evaluate("() => window.__adminbotVm && window.__adminbotVm.loadStatus && window.__adminbotVm.loadStatus({manual:true})")
    page.wait_for_timeout(850)
    return "loadStatus"


METRICS_JS = r"""() => {
  const pre = document.querySelector('.hb-ascii');
  const wrap = document.querySelector('.hb-wrap--ascii');
  const seg = document.querySelector('[data-status-seg="heartbeat"]');
  const vm = window.__adminbotVm || {};
  if (!pre) return { error: 'no heartbeat pre' };
  const rows = (pre.textContent || '').split('\n');
  const cs = getComputedStyle(pre);
  const wcs = wrap ? getComputedStyle(wrap) : null;
  const scs = seg ? getComputedStyle(seg) : null;
  const pr = pre.getBoundingClientRect();
  const wr = wrap ? wrap.getBoundingClientRect() : null;
  const sr = seg ? seg.getBoundingClientRect() : null;
  const badgeEls = seg ? [...seg.querySelectorAll('.badge')] : [];
  const health = seg ? seg.querySelector('.health-status-line') : null;
  const healthVisible = !!(health && health.getBoundingClientRect().width > 0 &&
    health.getBoundingClientRect().height > 0 && getComputedStyle(health).display !== 'none');
  const entries = (window.NeuralASCII && window.NeuralASCII.coordinator)
    ? window.NeuralASCII.coordinator.entries() : [];
  const coord = entries.find((x) => x.name === 'heartbeat') || null;
  // Independent glyph advance measurement with the same computed font.
  const glyphs = ['│', '─', '█', '▄', '▀', '╭', '╮', '╰', '╯', '╷', '┴', '·', ' ', '—', '0', '%'];
  const widths = {};
  try {
    const span = document.createElement('span');
    span.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;'
      + 'white-space:pre;padding:0;margin:0;border:0;display:inline-block;'
      + 'font-style:' + (cs.fontStyle || 'normal') + ';'
      + 'font-weight:' + (cs.fontWeight || 'normal') + ';'
      + 'font-size:' + cs.fontSize + ';'
      + 'font-family:' + cs.fontFamily + ';'
      + 'letter-spacing:' + (cs.letterSpacing || 'normal') + ';'
      + 'font-feature-settings:' + (cs.fontFeatureSettings || 'normal') + ';'
      + 'font-variant-ligatures:' + (cs.fontVariantLigatures || 'normal') + ';'
      + 'font-kerning:' + (cs.fontKerning || 'normal') + ';';
    document.body.appendChild(span);
    for (const g of glyphs) {
      span.textContent = g;
      let w = span.getBoundingClientRect().width;
      if (!(w > 0)) {
        span.textContent = g.repeat(10);
        w = span.getBoundingClientRect().width / 10;
      }
      widths[g] = w;
    }
    span.remove();
  } catch (e) {}
  const ws = Object.values(widths).filter((v) => v > 0);
  const glyphSpread = ws.length ? (Math.max(...ws) - Math.min(...ws)) : null;
  const statusBars = document.querySelector('.status-server__bars');
  return {
    view: [window.innerWidth, window.innerHeight],
    dpr: window.devicePixelRatio,
    token: window.__probeToken || null,
    rows: rows.length,
    cols: Math.max(0, ...rows.map((l) => l.length)),
    lens: [...new Set(rows.map((l) => l.length))],
    text: pre.textContent || '',
    sw: pre.scrollWidth, cw: pre.clientWidth,
    fits: pre.scrollWidth <= pre.clientWidth + 1,
    preRect: [Math.round(pr.x), Math.round(pr.y), Math.round(pr.width), Math.round(pr.height)],
    wrapRect: wr ? [Math.round(wr.x), Math.round(wr.y), Math.round(wr.width), Math.round(wr.height)] : null,
    segRect: sr ? [Math.round(sr.x), Math.round(sr.y), Math.round(sr.width), Math.round(sr.height)] : null,
    fontFamily: cs.fontFamily,
    fontSize: parseFloat(cs.fontSize),
    lineHeightPx: parseFloat(cs.lineHeight),
    whiteSpace: cs.whiteSpace,
    overflowWrap: cs.overflowWrap,
    wordBreak: cs.wordBreak,
    ligatures: cs.fontVariantLigatures,
    featureSettings: cs.fontFeatureSettings,
    fontKerning: cs.fontKerning,
    textRendering: cs.textRendering,
    transform: cs.transform,
    wrapTransform: wcs ? wcs.transform : null,
    segTransform: scs ? scs.transform : null,
    glyphWidths: widths,
    glyphSpread: glyphSpread,
    hbPx: vm.neuralHbFitPx, hbCh: vm.neuralHbChPx,
    hbSpread: vm.neuralHbChSpreadPx, hbEqual: vm.neuralHbChEqual,
    opts: vm.heartbeatAsciiOpts ? JSON.parse(JSON.stringify(vm.heartbeatAsciiOpts)) : null,
    value: vm.heartbeatAsciiOpts ? vm.heartbeatAsciiOpts.value : null,
    state: vm.hbState || null,
    reason: vm.hbReason || null,
    ema: typeof vm.hbEma === 'number' ? vm.hbEma : null,
    tip: vm.heartbeatTip ? JSON.parse(JSON.stringify(vm.heartbeatTip)) : null,
    badgeText: badgeEls.length ? (badgeEls[0].textContent || '').trim() : null,
    badgeCount: badgeEls.length,
    badgeClass: badgeEls.length ? String(badgeEls[0].className || '') : '',
    healthPresent: !!health,
    healthVisible: healthVisible,
    healthText: health ? (health.innerText || '').trim().replace(/\s+/g, ' ') : '',
    headText: seg ? (seg.querySelector('.status-health__head') || {}).innerText || '' : '',
    coord: coord ? { t: coord.t, fps: coord.fps, visible: coord.visible, reduced: coord.reduced } : null,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    bodyOverflow: document.body.scrollWidth > document.body.clientWidth + 1,
    mainOverflow: (() => { const m = document.querySelector('main.scroll-area, .nc-main');
      return m ? m.scrollWidth > m.clientWidth + 1 : null; })(),
    statusBarsText: statusBars ? statusBars.textContent : null,
    statusSysCpu: vm.statusSys ? vm.statusSys.cpu : null,
  };
}"""


def layout_violations(m):
    """Independent geometry/collision checks on the real rendered text."""
    errs = []
    if not m or m.get("error"):
        return ["no metrics"]
    rows = (m.get("text") or "").split("\n")
    cols = m.get("cols", 0)
    compact = m["rows"] == 28
    if not compact and m["rows"] != 15:
        errs.append("unexpected rows " + str(m["rows"]))
    if any(len(l) != cols for l in rows):
        errs.append("line widths differ from cols")
    if compact:
        if cols < 20:
            errs.append("compact cols too small")
        if rows[15] != "─" * cols:
            errs.append("compact divider row 15 is not single full-width line")
        label = "CPU %"
        ls = max(0, (cols - len(label)) // 2)
        if rows[16][ls:ls + len(label)] != label or rows[16].strip() != label:
            errs.append("compact label not centered CPU %")
        digit_rows = range(18, 23)
        sep_row = 23
        heart_rows = range(24, 27)
        margin_row = 27
        if rows[sep_row].strip():
            errs.append("compact separator row 23 not empty")
        if rows[margin_row].strip():
            errs.append("compact bottom margin row 27 not empty")
        panel_slice = lambda r: rows[r]
    else:
        if cols < 40:
            errs.append("wide cols too small")
        # Normal values up to 3 digits use 20-col panel; 1-col left margin.
        panel_w = 20
        panel_x = cols - panel_w
        divider_x = panel_x - 2
        if not (0 <= divider_x < cols):
            errs.append("wide divider out of range")
        else:
            if any(rows[r][divider_x] != "│" for r in range(1, 14)):
                errs.append("wide divider not vertical rows 1..13")
        if rows[2][panel_x:].strip() != "CPU %":
            errs.append("wide header not unified CPU % group")
        digit_rows = range(4, 9)
        sep_row = 9
        heart_rows = range(10, 13)
        margin_row = 14
        if rows[sep_row][panel_x:].strip():
            errs.append("wide panel separator row 9 not empty")
        if rows[margin_row][panel_x:].strip():
            errs.append("wide panel bottom margin row 14 not empty")
        panel_slice = lambda r: rows[r][panel_x:]
    for r in digit_rows:
        seg = panel_slice(r)
        if any(ch in seg for ch in "▄▀│╭╮╰╯─╷┴·%A-Za-z"):
            errs.append(f"digit row {r} contains non-digit/wave glyphs: {seg!r}")
    for r in heart_rows:
        seg = panel_slice(r)
        if any(ch in seg for ch in "╭╮╰╯─│╷┴·%A-Za-z0123456789"):
            errs.append(f"heart row {r} contains digit/wave glyphs: {seg!r}")
    if min(heart_rows) - max(digit_rows) < 2:
        errs.append("no reserved empty row between digits and heart")
    # digit/heart actually rendered for values or dash for missing
    all_digits = "".join(panel_slice(r) for r in digit_rows)
    if m.get("value") is None:
        if "—" not in all_digits:
            errs.append("missing value shows no dash")
    else:
        if "█" not in all_digits:
            errs.append("value shows no block digits")
    return errs


def wave_ink(m):
    """Wave glyph count in the plot area only (excludes wide divider/readout)."""
    rows = (m.get("text") or "").split("\n")
    compact = m.get("rows") == 28
    cols = m.get("cols") or 0
    wave = set("─│╭╮╰╯╷┴")
    total = 0
    if compact:
        for line in rows[:15]:
            total += sum(1 for ch in line if ch in wave)
    else:
        plot_end = max(0, cols - 20 - 2)
        for line in rows[:15]:
            total += sum(1 for ch in line[:plot_end] if ch in wave)
    return total


def heart_band(m):
    rows = (m.get("text") or "").split("\n")
    if m.get("rows") == 28:
        return "\n".join(rows[24:27])
    cols = m.get("cols") or 0
    return "\n".join(line[max(0, cols - 20):] for line in rows[10:13])


def apply_cpu(page, value, expect_state, *, missing=False, stale=False):
    """Set fixture fault, trigger real refresh, pass dwell (<=3 polls)."""
    fault(server_missing=bool(missing), status_stale=bool(stale),
          server_cpu_percent=(51.1 if value is None else float(value)))
    last = None
    for i in range(4):
        click_refresh(page)
        try:
            page.wait_for_function("""() => {
              const vm = window.__adminbotVm;
              const o = vm && vm.heartbeatAsciiOpts;
              return !!o && !!document.querySelector('.hb-ascii');
            }""", timeout=8000)
        except Exception:
            pass
        m = page.evaluate(METRICS_JS)
        last = m
        if value is None:
            if m.get("state") == "unknown" and m.get("value") is None:
                break
        else:
            val = m.get("value")
            if val is not None and abs(float(val) - float(value)) < 0.001 and m.get("state") == expect_state:
                break
        page.wait_for_timeout(500)
    return last


def read_png(path):
    data = pathlib.Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not png")
    pos, idat = 8, b""
    w = h = bd = ct = None
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", chunk[:10])
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
    if bd != 8 or ct not in (2, 6):
        raise ValueError("unsupported png format")
    ch = 3 if ct == 2 else 4
    stride = w * ch
    raw = zlib.decompress(idat)
    out = bytearray(h * stride)
    prev = bytearray(stride)
    i = 0
    for y in range(h):
        f = raw[i]
        i += 1
        line = bytearray(raw[i:i + stride])
        i += stride
        if f == 1:
            for x in range(ch, stride):
                line[x] = (line[x] + line[x - ch]) & 255
        elif f == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x - ch] if x >= ch else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - ch] if x >= ch else 0
                b = prev[x]
                c = prev[x - ch] if x >= ch else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, ch, out


def joint_continuity(png_path):
    """Fractional-DPR pixel check: find the longest bright vertical run
    inside the digit/heart band and the trace band; a 1-2px seam inside a
    connected block/vertical glyph would split a run. Report all bright runs
    in central columns as raw evidence."""
    w, h, ch, px = read_png(png_path)
    def bright(x, y):
        idx = (y * w + x) * ch
        return px[idx] + px[idx + 1] + px[idx + 2] > 300
    runs = []
    for x in range(w):
        on = False
        start = 0
        for y in range(h):
            b = bright(x, y)
            if b and not on:
                start = y
                on = True
            elif not b and on:
                if y - start >= 3:
                    runs.append([y - start, start, y - 1, x])
                on = False
        if on and h - start >= 3:
            runs.append([h - start, start, h - 1, x])
    runs.sort(reverse=True)
    return {"w": w, "h": h, "longestRuns": runs[:12],
            "maxRun": runs[0][0] if runs else 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9531)
    args = ap.parse_args()
    global PORT, BASE, API
    PORT = args.port
    BASE = f"http://127.0.0.1:{PORT}/web/"
    API = f"http://127.0.0.1:{PORT}"

    head_commit = git_out("rev-parse", "HEAD")
    branch = git_out("rev-parse", "--abbrev-ref", "HEAD")
    product_commit = git_out("log", "-1", "--format=%H", "--", "web", "tests")
    worktree_status = git_out("status", "--porcelain").splitlines()
    probe_path = EV / "scripts" / "probe_r04_02.py"
    report = {
        "probe": "R04-02 heartbeat rendered evidence (ADMIN-UI-R2-CORRECTIVE-04)",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "head_commit": head_commit,
        "base_commit": "382df005505f8198b5255a1c8a0d6b2a32d0d422",
        "product_commit": product_commit,
        "branch": branch,
        "worktree_status_at_start": worktree_status,
        "probe_script_path": str(probe_path.relative_to(ROOT)),
        "probe_script_sha256": sha256_file(probe_path),
        "fixture_server_path": str(FIXTURE.relative_to(ROOT)),
        "fixture_server_sha256": sha256_file(FIXTURE),
        "environment_note": ("Headless Chromium/SwiftShader loopback fixture; no production, "
                             "Telegram, real device/Android WebView, or live network. "
                             "Background/visibility change is emulated via document.hidden "
                             "override + visibilitychange dispatch; not an OS sleep test."),
        "checks": CHECKS,
        "failures": FAILURES,
    }
    # clean only this feature's generated outputs
    for pat in ("*.jpg", "*.png"):
        for p in list((EV / "shots").glob(pat)):
            p.unlink()
    for p in list((EV / "frames").glob("*.jpg")):
        p.unlink()

    logf = open("/tmp/opencode/r04_02_fixture.log", "w")
    srv = subprocess.Popen([sys.executable, str(FIXTURE), "--port", str(PORT),
                            "--root", str(ROOT)],
                           stdout=logf, stderr=subprocess.STDOUT)
    time.sleep(1.2)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium", args=ARGS)
            report["environment"] = {"browser": browser.version}
            errors = []

            # ── 1. Desktop 1440: geometry, copy, tooltip, update, values ──
            reset()
            fault(server_cpu_percent=51.1, server_mem_percent=61, server_disk_percent=51)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script("window.__probeToken = 'r04-02-' + Date.now();")
            boot(page)
            ensure_heartbeat_in_view(page)
            m = page.evaluate(METRICS_JS)
            report["initial_1440"] = m
            check(m["rows"] == 15 and m["opts"]["compact"] is False,
                  "1440 uses wide layout", {"rows": m["rows"], "cols": m["cols"], "opts": m["opts"]})
            check(m["cols"] == 72, "1440 measured container yields 72 columns", m["cols"])
            check(not layout_violations(m), "1440 wide geometry/no collision valid",
                  layout_violations(m))
            check(m["fits"] and not m["docOverflow"] and not m["mainOverflow"],
                  "1440 heartbeat fits container/main without horizontal overflow",
                  {"sw": m["sw"], "cw": m["cw"], "docOverflow": m["docOverflow"], "main": m["mainOverflow"]})
            check(m["fontSize"] >= 11.95 and m["lineHeightPx"] == 13,
                  "readable 12px font with integer 13px row height",
                  {"fontSize": m["fontSize"], "lineHeight": m["lineHeightPx"]})
            check(m["transform"] == "none" and m["wrapTransform"] == "none" and m["segTransform"] == "none",
                  "heartbeat/card not transform-scaled",
                  {"pre": m["transform"], "wrap": m["wrapTransform"], "seg": m["segTransform"]})
            check(m["whiteSpace"] == "pre" and m["overflowWrap"] == "normal" and m["wordBreak"] == "normal",
                  "spaces preserved, wrapping disabled",
                  {"ws": m["whiteSpace"], "ow": m["overflowWrap"], "wb": m["wordBreak"]})
            check("none" in str(m["ligatures"]).lower() and m["fontKerning"] == "none",
                  "ligatures/kerning disabled",
                  {"ligatures": m["ligatures"], "kerning": m["fontKerning"], "features": m["featureSettings"]})
            check(m["glyphSpread"] is not None and m["glyphSpread"] <= 0.05,
                  "line/block/space/readout glyphs share one advance",
                  {"spread": m["glyphSpread"], "widths": m["glyphWidths"]})
            check(m["hbEqual"] is True and (m["hbSpread"] or 0) <= 0.05,
                  "app measured equal heartbeat glyph advance",
                  {"hbCh": m["hbCh"], "spread": m["hbSpread"], "equal": m["hbEqual"]})
            check(m["opts"]["value"] == 51.1 and m["statusSysCpu"] == 51.1,
                  "heartbeat adapter uses same CPU sample as Server",
                  {"optsValue": m["opts"]["value"], "serverCpu": m["statusSysCpu"]})
            check("51.1%" in (m["statusBarsText"] or ""), "Server displays exact 51.1% CPU",
                  m["statusBarsText"])
            check(m["value"] is not None and "█" in m["text"], "big number rendered from real CPU")
            check(m["badgeCount"] == 1 and m["badgeText"] == "норма",
                  "one state badge near title (normal)", {"count": m["badgeCount"], "badge": m["badgeText"]})
            check(m["healthVisible"] is False,
                  "normal state removes repeated health sentence row",
                  {"present": m["healthPresent"], "visible": m["healthVisible"], "text": m["healthText"]})
            check("нагрузка в норме" not in (m["headText"] or ""),
                  "normal header has no repeated load sentence", m["headText"])
            check(m["tip"]["cpu"] == "51.1%" and m["tip"]["load"] == "61%" and
                  m["tip"]["updated"] != "—",
                  "tooltip keeps exact CPU, smoothed combined load 61% and observation time",
                  m["tip"])
            shot(page, "r0402_heartbeat_wide_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))
            shot(page, "r0402_health_block_1440.jpg", page.locator('[data-status-health]'))

            # Mouse tooltip open/close + keyboard Escape
            wrap = page.locator(".hb-wrap--ascii")
            box = wrap.bounding_box()
            page.mouse.move(box["x"] + box["width"] * 0.35, box["y"] + box["height"] * 0.4)
            page.wait_for_timeout(240)
            tip_open = page.evaluate("""() => {
              const tip = document.querySelector('#hb-tip');
              const pre = document.querySelector('.hb-ascii');
              if (!tip) return { open: false };
              const tr = tip.getBoundingClientRect(), pr = pre.getBoundingClientRect();
              const wr = document.querySelector('.hb-wrap--ascii').getBoundingClientRect();
              return { open: true, text: (tip.innerText || '').trim().replace(/\\s+/g, ' '),
                overlapTrace: !(tr.top >= pr.bottom - 1 || tr.bottom <= pr.top + 1),
                belowWrap: tr.top >= wr.top - 1, role: tip.getAttribute('role'),
                z: getComputedStyle(tip).zIndex,
                rightWithin: tr.right <= window.innerWidth + 1 };
            }""")
            shot(page, "r0402_tooltip_mouse_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))
            page.mouse.move(1300, 80)
            page.wait_for_timeout(220)
            tip_closed = page.evaluate("() => !document.querySelector('#hb-tip')")
            wrap.focus()
            page.keyboard.press("Enter")
            page.wait_for_timeout(150)
            tip_kbd = page.evaluate("() => !!document.querySelector('#hb-tip')")
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            tip_esc = page.evaluate("() => !document.querySelector('#hb-tip')")
            report["tooltip_desktop"] = {"open": tip_open, "closedOnLeave": tip_closed,
                                         "openOnEnter": tip_kbd, "closedOnEscape": tip_esc}
            check(tip_open.get("open") is True and tip_open.get("role") == "tooltip" and
                  not tip_open.get("overlapTrace") and tip_open.get("belowWrap"),
                  "mouse tooltip opens below widget without covering trace and stays in viewport",
                  tip_open)
            tip_text = tip_open.get("text", "")
            check("CPU: 51.1%" in tip_text and "Общая нагрузка: 61%" in tip_text and
                  "сглаженная оценка" in tip_text and "ЭКГ декоративна" in tip_text and
                  "Обновлено:" in tip_text and "bpm" not in tip_text.lower(),
                  "tooltip details explain smoothed load, decorative ECG, exact value/time",
                  tip_text)
            check(tip_closed and tip_kbd and tip_esc,
                  "tooltip closes on mouseleave/Escape and opens by keyboard",
                  {"leave": tip_closed, "enter": tip_kbd, "esc": tip_esc})

            # Sequential frames over 8s (~4 wide passes)
            ensure_heartbeat_in_view(page)
            seq_wide = []
            for i in range(8):
                mf = page.evaluate(METRICS_JS)
                seq_wide.append({
                    "i": i, "t": (mf.get("coord") or {}).get("t"),
                    "textHash": hashlib.sha256((mf.get("text") or "").encode()).hexdigest()[:16],
                    "rows": mf["rows"], "cols": mf["cols"],
                    "value": mf["value"], "state": mf["state"],
                    "layoutErrors": layout_violations(mf),
                    "heart": heart_band(mf),
                })
                frame_shot(page, f"r0402_wide_seq_{i}.jpg",
                           page.locator(".hb-wrap--ascii"))
                if i < 7:
                    page.wait_for_timeout(1000)
            report["frames_wide"] = seq_wide
            check(len({f["textHash"] for f in seq_wide}) >= 4 and
                  len({f["heart"] for f in seq_wide}) >= 2,
                  "wide sequential frames animate sweep and heart pulse",
                  {"hashes": [f["textHash"] for f in seq_wide]})
            check(all(not f["layoutErrors"] for f in seq_wide),
                  "wide sequential frames keep geometry/no collision",
                  [f["layoutErrors"] for f in seq_wide if f["layoutErrors"]])

            # Update without jumps: real refresh with changed CPU; phase not reset.
            ensure_heartbeat_in_view(page)
            before = page.evaluate(METRICS_JS)
            fault(server_cpu_percent=88.0)
            refresh_src = click_refresh(page)
            click_refresh(page)  # dwell confirmation for warning
            page.wait_for_function("() => { const v=window.__adminbotVm; return v && v.heartbeatAsciiOpts && v.heartbeatAsciiOpts.value === 88; }", timeout=8000)
            page.wait_for_timeout(250)
            after = page.evaluate(METRICS_JS)
            report["update_88"] = {"refreshVia": refresh_src,
                                   "beforeT": (before.get("coord") or {}).get("t"),
                                   "afterT": (after.get("coord") or {}).get("t"),
                                   "beforeValue": before.get("value"), "afterValue": after.get("value"),
                                   "state": after.get("state"), "badge": after.get("badgeText"),
                                   "healthVisible": after.get("healthVisible"),
                                   "healthText": after.get("healthText"),
                                   "reason": after.get("reason")}
            check(after["value"] == 88 and after["statusSysCpu"] == 88 and
                  abs(after["opts"]["value"] - 88) < 0.001,
                  "big number updates to rounded CPU 88 from same Server sample",
                  report["update_88"])
            check(after["state"] == "warning" and after["badgeText"] == "внимание" and
                  after["healthVisible"] and "повышенная нагрузка" in (after["healthText"] or ""),
                  "warning state shows badge + reason line",
                  {"state": after.get("state"), "badge": after.get("badgeText"),
                   "health": after.get("healthText"), "reason": after.get("reason")})
            tb = (before.get("coord") or {}).get("t") or 0
            ta = (after.get("coord") or {}).get("t") or 0
            check(ta > tb and (ta - tb) < 8,
                  "coordinator phase advances continuously across data update (no reset/jump)",
                  {"beforeT": tb, "afterT": ta, "delta": ta - tb})
            check(not layout_violations(after), "geometry/no collision after value update",
                  layout_violations(after))
            shot(page, "r0402_warning_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))

            # Values 0/7/10/44/51/88/99/100 + missing in real DOM
            value_matrix = {}
            expected_states = {0: "healthy", 7: "healthy", 10: "healthy", 44: "healthy",
                               51: "healthy", 88: "warning", 99: "critical", 100: "critical"}
            for val in [0, 7, 10, 44, 51, 88, 99, 100]:
                m_v = apply_cpu(page, val, expected_states[val])
                viol = layout_violations(m_v)
                value_matrix[str(val)] = {
                    "state": m_v.get("state"), "reason": m_v.get("reason"),
                    "value": m_v.get("value"), "digitsMask": "\n".join((m_v.get("text") or "").split("\n")[4:9]),
                    "badge": m_v.get("badgeText"), "healthVisible": m_v.get("healthVisible"),
                    "healthText": m_v.get("healthText"), "violations": viol,
                    "waveInk": wave_ink(m_v),
                }
                check(m_v.get("state") == expected_states[val] and
                      m_v.get("value") is not None and abs(float(m_v["value"]) - val) < 0.001,
                      f"value {val}: state {expected_states[val]} and real CPU value",
                      {k: value_matrix[str(val)][k] for k in ("state", "value", "reason", "badge")})
                check(not viol, f"value {val}: no collision/width violation", viol)
                if val == 0:
                    check("█" in value_matrix["0"]["digitsMask"] and "—" not in value_matrix["0"]["digitsMask"],
                          "value 0 renders real block zero, not dash")
                if val in (88, 99, 100):
                    # non-healthy reason visible in header
                    check(m_v.get("healthVisible") and m_v.get("healthText"),
                          f"value {val}: header shows state/reason line", m_v.get("healthText"))
                shot(page, f"r0402_value_{val}_1440.jpg",
                     page.locator('[data-status-seg="heartbeat"]'))
            # missing sample
            m_miss = apply_cpu(page, None, "unknown", missing=True)
            miss_viol = layout_violations(m_miss)
            report["value_matrix"] = value_matrix
            report["missing"] = {"state": m_miss.get("state"), "reason": m_miss.get("reason"),
                                 "value": m_miss.get("value"), "badge": m_miss.get("badgeText"),
                                 "healthVisible": m_miss.get("healthVisible"),
                                 "healthText": m_miss.get("healthText"),
                                 "hasDash": "—" in (m_miss.get("text") or ""),
                                 "waveInk": wave_ink(m_miss),
                                 "violations": miss_viol}
            check(m_miss.get("state") == "unknown" and m_miss.get("value") is None and
                  "—" in (m_miss.get("text") or "") and "нет данных" in (m_miss.get("reason") or ""),
                  "missing sample -> unknown, dash, no fake value",
                  {k: report["missing"][k] for k in ("state", "reason", "value", "hasDash")})
            check(m_miss.get("healthVisible") and "нет данных" in (m_miss.get("healthText") or ""),
                  "missing reason visible in header", m_miss.get("healthText"))
            check(not miss_viol, "missing sample geometry/no collision", miss_viol)
            check(wave_ink(m_miss) == 0,
                  "missing sample stops healthy waveform/pulse",
                  wave_ink(m_miss))
            shot(page, "r0402_missing_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))

            # stale
            m_stale = apply_cpu(page, None, "unknown", stale=True)
            report["stale"] = {"state": m_stale.get("state"), "reason": m_stale.get("reason"),
                               "value": m_stale.get("value"), "badge": m_stale.get("badgeText"),
                               "healthText": m_stale.get("healthText"),
                               "waveInk": wave_ink(m_stale)}
            check(m_stale.get("state") == "unknown" and m_stale.get("value") is None and
                  "устарел" in (m_stale.get("reason") or "") and
                  (m_stale.get("healthText") or "").find("устарел") >= 0,
                  "stale telemetry -> unknown with distinct stale reason and no pulse",
                  report["stale"])
            shot(page, "r0402_stale_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))

            # recover normal
            m_rec = apply_cpu(page, 51, "healthy")
            check(m_rec.get("state") == "healthy" and m_rec.get("value") == 51 and
                  not layout_violations(m_rec),
                  "recovery after stale/missing returns healthy real value",
                  {"state": m_rec.get("state"), "value": m_rec.get("value")})

            # unavailable: HTTP 503 after confirmed data. The existing status
            # error window replaces the data panel (R03 contract); verify the
            # unavailable cause is distinct in state/tooltip data and the error
            # card shows the reason + retry, then recover through retry click.
            fault(server_missing=False, status_stale=False, status_http=503, summary_http=503)
            click_refresh(page)
            page.wait_for_function("() => { const v=window.__adminbotVm; return v && v.hbState === 'unknown' && /недоступ/.test(v.hbReason || ''); }", timeout=8000)
            unavail = page.evaluate("""() => {
              const vm = window.__adminbotVm || {};
              const card = document.querySelector('[data-status-error]');
              const retry = document.querySelector('[data-status-error-retry]');
              const pre = document.querySelector('.hb-ascii');
              return {
                state: vm.hbState, reason: vm.hbReason,
                value: vm.heartbeatAsciiOpts ? vm.heartbeatAsciiOpts.value : null,
                heartbeatMounted: !!pre,
                errorVisible: !!(card && card.getBoundingClientRect().width > 2),
                errorText: card ? (card.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 220) : '',
                retryVisible: !!(retry && retry.getBoundingClientRect().width > 2),
              };
            }""")
            report["unavailable"] = unavail
            check(unavail["state"] == "unknown" and unavail["value"] is None and
                  "недоступ" in (unavail["reason"] or "") and unavail["errorVisible"] and
                  unavail["retryVisible"] and "HTTP 503" in (unavail["errorText"] or ""),
                  "status unavailable -> distinct reason, no fake value, error cause + retry shown",
                  unavail)
            shot(page, "r0402_unavailable_1440.jpg")
            fault(status_http=0, summary_http=0)
            if page.locator('[data-status-error-retry]').count():
                page.locator('[data-status-error-retry]').click()
            else:
                page.evaluate("() => window.__adminbotVm && window.__adminbotVm.loadStatus({manual:true})")
            page.wait_for_timeout(1100)
            page.wait_for_function("() => { const v=window.__adminbotVm; return v && v.hbState === 'healthy' && v.heartbeatAsciiOpts && v.heartbeatAsciiOpts.value !== null; }", timeout=9000)
            m_rec2 = page.evaluate(METRICS_JS)
            check(m_rec2.get("state") == "healthy" and m_rec2.get("value") is not None,
                  "recovery after HTTP 503 via retry",
                  {"state": m_rec2.get("state"), "value": m_rec2.get("value")})

            # disabled bot
            fault(status_bot_state="stopped", server_cpu_percent=51.0)
            click_refresh(page)
            page.wait_for_function("() => { const v=window.__adminbotVm; return v && v.hbState === 'disabled'; }", timeout=8000)
            m_dis = page.evaluate(METRICS_JS)
            report["disabled"] = {"state": m_dis.get("state"), "reason": m_dis.get("reason"),
                                  "badge": m_dis.get("badgeText"), "healthText": m_dis.get("healthText"),
                                  "waveInk": wave_ink(m_dis)}
            check(m_dis.get("state") == "disabled" and "остановлен" in (m_dis.get("reason") or "") and
                  wave_ink(m_dis) == 0,
                  "disabled bot -> disabled state, distinct reason, stopped pulse",
                  report["disabled"])
            shot(page, "r0402_disabled_1440.jpg", page.locator('[data-status-seg="heartbeat"]'))
            fault(status_bot_state="", server_cpu_percent=51.1)
            click_refresh(page)
            page.wait_for_timeout(700)

            # ── 2. Width matrix + transitions + resize without reload ────
            token0 = page.evaluate("() => window.__probeToken")
            widths = [320, 360, 390, 412, 600, 639, 640, 641, 650,
                      768, 860, 1023, 1024, 1025, 1366, 1431, 1432, 1433, 1440, 1600]
            width_res = {}
            transitions = {"around_640": [], "around_1024": [], "around_1432": []}
            for w in widths:
                h = 700 if w <= 412 else (844 if w <= 640 else 900)
                page.set_viewport_size({"width": w, "height": h})
                page.wait_for_timeout(620)
                mw = page.evaluate(METRICS_JS)
                viol = layout_violations(mw)
                compact = mw["rows"] == 28
                fit_expect = max(20, int((float(mw["hbPx"] or 0) - 1) / float(mw["hbCh"] or 1))) if mw.get("hbPx") and mw.get("hbCh") else None
                width_res[str(w)] = {
                    "view": mw["view"], "rows": mw["rows"], "cols": mw["cols"],
                    "compact": compact, "hbPx": mw["hbPx"], "hbCh": mw["hbCh"],
                    "fitExpect": fit_expect, "opts": mw["opts"],
                    "sw": mw["sw"], "cw": mw["cw"], "fits": mw["fits"],
                    "fontSize": mw["fontSize"], "lineHeightPx": mw["lineHeightPx"],
                    "glyphSpread": mw["glyphSpread"],
                    "token": mw["token"], "docOverflow": mw["docOverflow"],
                    "mainOverflow": mw["mainOverflow"], "violations": viol,
                    "badge": mw["badgeText"], "healthVisible": mw["healthVisible"],
                    "t": (mw.get("coord") or {}).get("t"),
                    "preRect": mw["preRect"], "segRect": mw["segRect"],
                }
                check(not viol, f"width {w}: layout/no collision valid", viol)
                check(mw["fits"] and not mw["docOverflow"] and not mw["mainOverflow"],
                      f"width {w}: no container/page horizontal overflow",
                      {"sw": mw["sw"], "cw": mw["cw"], "doc": mw["docOverflow"], "main": mw["mainOverflow"]})
                check(compact == (mw["cols"] < 72),
                      f"width {w}: layout chosen by measured cols (<72 compact)",
                      {"cols": mw["cols"], "compact": compact, "hbPx": mw["hbPx"], "hbCh": mw["hbCh"]})
                if fit_expect is not None:
                    check(mw["cols"] >= fit_expect - 1 and mw["cols"] <= fit_expect + 1,
                          f"width {w}: cols match measured inner width/font metrics",
                          {"cols": mw["cols"], "expect": fit_expect, "hbPx": mw["hbPx"], "hbCh": mw["hbCh"]})
                check(mw["fontSize"] >= 11.95 and mw["glyphSpread"] is not None and
                      mw["glyphSpread"] <= 0.05,
                      f"width {w}: readable font + equal glyph advance",
                      {"fontSize": mw["fontSize"], "spread": mw["glyphSpread"]})
                check(mw["token"] == token0, f"width {w}: same document after resize (no reload)")
                if w in (600, 639, 640, 641):
                    transitions["around_640"].append((w, compact, mw["cols"]))
                if w in (1023, 1024, 1025):
                    transitions["around_1024"].append((w, compact, mw["cols"]))
                if w in (1431, 1432, 1433):
                    transitions["around_1432"].append((w, compact, mw["cols"]))
                if w in (320, 360, 390, 412, 768, 860, 1024, 1366, 1440, 1600):
                    shot(page, f"r0402_width_{w}.jpg", page.locator('[data-status-seg="heartbeat"]'))
            report["widths"] = width_res
            report["transitions"] = transitions
            ts = [width_res[str(w)]["t"] for w in widths if width_res[str(w)]["t"] is not None]
            check(all(ts[i + 1] >= ts[i] for i in range(len(ts) - 1)) and ts[-1] > ts[0],
                  "resize without reload keeps animation phase advancing (no reset)",
                  {"firstT": ts[0], "lastT": ts[-1]})
            # 1024/1440 layout transition observed around expected ranges
            check(any(v[1] for v in transitions["around_1024"]) and
                  any(not v[1] for v in transitions["around_1024"]),
                  "layout transition observed around 1024", transitions["around_1024"])
            check(any(v[1] for v in transitions["around_1432"]) and
                  any(not v[1] for v in transitions["around_1432"]),
                  "layout transition observed around 1432", transitions["around_1432"])
            check(any(v[1] for v in transitions["around_640"]) and
                  any(not v[1] for v in transitions["around_640"]),
                  "layout transition observed around 640", transitions["around_640"])

            # ── 3. Compact 390 mobile: touch tooltip + frames over 3 passes ─
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(700)
            ensure_heartbeat_in_view(page)
            m390 = page.evaluate(METRICS_JS)
            report["mobile_390"] = {k: m390.get(k) for k in
                                    ("view", "rows", "cols", "opts", "hbPx", "hbCh", "fits", "sw", "cw",
                                     "fontSize", "lineHeightPx", "glyphSpread", "value", "state", "badgeText")}
            check(m390["rows"] == 28 and m390["opts"]["compact"] is True and
                  not layout_violations(m390) and m390["fits"] and not m390["docOverflow"],
                  "390 compact layout valid/fits/no collision", {
                      "rows": m390["rows"], "cols": m390["cols"], "viol": layout_violations(m390)})
            shot(page, "r0402_heartbeat_390x844.jpg", page.locator('[data-status-seg="heartbeat"]'))
            # sequential compact frames over 5.6s (>3 passes at 42 cols/25cps)
            seq_compact = []
            for i in range(9):
                mf = page.evaluate(METRICS_JS)
                seq_compact.append({
                    "i": i, "t": (mf.get("coord") or {}).get("t"),
                    "textHash": hashlib.sha256((mf.get("text") or "").encode()).hexdigest()[:16],
                    "rows": mf["rows"], "cols": mf["cols"], "value": mf["value"],
                    "layoutErrors": layout_violations(mf),
                    "heart": heart_band(mf),
                })
                frame_shot(page, f"r0402_compact_seq_{i}.jpg",
                           page.locator(".hb-wrap--ascii"))
                if i < 8:
                    page.wait_for_timeout(700)
            report["frames_compact"] = seq_compact
            check(len({f["textHash"] for f in seq_compact}) >= 4 and
                  len({f["heart"] for f in seq_compact}) >= 2 and
                  all(not f["layoutErrors"] for f in seq_compact),
                  "compact sequential frames animate sweep/heart with valid geometry",
                  {"hashes": [f["textHash"] for f in seq_compact],
                   "errors": [f["layoutErrors"] for f in seq_compact if f["layoutErrors"]]})

            # Touch context for real tap tooltip
            tctx = browser.new_context(viewport={"width": 390, "height": 844},
                                       has_touch=True, is_mobile=True, device_scale_factor=1.5)
            tpage = tctx.new_page()
            tpage.on("pageerror", lambda e: errors.append(str(e)))
            tpage.add_init_script("window.__probeToken = 'r04-02-touch-' + Date.now();")
            boot(tpage, wait_ms=1700)
            ensure_heartbeat_in_view(tpage)
            twrap = tpage.locator(".hb-wrap--ascii")
            tw = twrap.bounding_box()
            tpage.touchscreen.tap(tw["x"] + tw["width"] * 0.5, tw["y"] + tw["height"] * 0.5)
            tpage.wait_for_timeout(260)
            tip_touch = tpage.evaluate("""() => {
              const tip = document.querySelector('#hb-tip');
              if (!tip) return { open: false };
              const tr = tip.getBoundingClientRect();
              const pre = document.querySelector('.hb-ascii').getBoundingClientRect();
              return { open: true, text: (tip.innerText || '').trim().replace(/\\s+/g, ' '),
                role: tip.getAttribute('role'), rightWithin: tr.right <= innerWidth + 1,
                leftWithin: tr.left >= -1, overlapTrace: !(tr.top >= pre.bottom - 1 || tr.bottom <= pre.top + 1) };
            }""")
            shot(tpage, "r0402_tooltip_touch_390.jpg", tpage.locator('[data-status-seg="heartbeat"]'))
            tpage.touchscreen.tap(10, 10)
            tpage.wait_for_timeout(220)
            tip_touch_closed = tpage.evaluate("() => !document.querySelector('#hb-tip')")
            report["tooltip_touch"] = {"open": tip_touch, "closedOutside": tip_touch_closed}
            check(tip_touch.get("open") is True and tip_touch.get("role") == "tooltip" and
                  "CPU: 51.1%" in tip_touch.get("text", "") and
                  "ЭКГ декоративна" in tip_touch.get("text", "") and
                  tip_touch.get("rightWithin") and tip_touch.get("leftWithin") and
                  not tip_touch.get("overlapTrace"),
                  "touch tap opens tooltip on mobile without viewport overflow/cover",
                  tip_touch)
            check(tip_touch_closed, "touch outside closes tooltip")

            # ── 4. Return from background (emulated visibility) ───────────
            tpage.evaluate("""() => {
              window.__hiddenState = false;
              Object.defineProperty(document, 'hidden', { configurable: true,
                get: () => window.__hiddenState });
              window.__hiddenState = true;
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
            t_hide = tpage.evaluate("() => { const e=NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat'); return e ? e.t : null; }")
            tpage.wait_for_timeout(1200)
            t_hide2 = tpage.evaluate("() => { const e=NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat'); return e ? e.t : null; }")
            tpage.evaluate("""() => {
              window.__hiddenState = false;
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
            tpage.wait_for_timeout(900)
            t_resume = tpage.evaluate("() => { const e=NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat'); return e ? e.t : null; }")
            m_res = tpage.evaluate(METRICS_JS)
            report["background_emulated"] = {
                "note": "document.hidden overridden + visibilitychange dispatched; not real OS/WebView background",
                "tHiddenStart": t_hide, "tHiddenEnd": t_hide2, "tResumed": t_resume,
                "state": m_res.get("state"), "value": m_res.get("value"),
                "rows": m_res.get("rows"), "cols": m_res.get("cols"),
                "fits": m_res.get("fits"), "violations": layout_violations(m_res),
                "coord": m_res.get("coord"),
            }
            check(t_hide2 is not None and (t_hide2 - t_hide) < 0.25,
                  "hidden tab pauses heartbeat coordinator phase",
                  {"start": t_hide, "end": t_hide2, "delta": (t_hide2 or 0) - (t_hide or 0)})
            check(t_resume is not None and (t_resume - t_hide2) > 0.1 and (t_resume - t_hide2) < 1.8,
                  "resume continues phase without background jump",
                  {"pausedT": t_hide2, "resumedT": t_resume, "delta": (t_resume or 0) - (t_hide2 or 0)})
            check(m_res.get("state") == "healthy" and m_res.get("value") is not None and
                  not layout_violations(m_res),
                  "status reflow after return keeps healthy value/layout",
                  {"state": m_res.get("state"), "value": m_res.get("value"), "viol": layout_violations(m_res)})

            # ── 5. Fractional DPR pixel joints (1.5x screenshot) ──────────
            ensure_heartbeat_in_view(tpage)
            dpr_path = EV / "shots" / "r0402_dpr15_390_heartbeat.png"
            tpage.locator(".hb-wrap--ascii").screenshot(path=str(dpr_path), type="png")
            joints = joint_continuity(dpr_path)
            report["fractional_dpr"] = {"dpr": 1.5, "png": str(dpr_path.relative_to(EV)),
                                        "analysis": joints}
            # Long continuous bright vertical runs prove block digits/heart rows
            # and the tall R-peak line have no 1px seams at fractional DPR 1.5.
            check(joints["maxRun"] >= 130 and
                  sum(1 for r in joints["longestRuns"] if r[0] >= 90) >= 3,
                  "fractional-DPR rendering keeps continuous vertical block/trace runs (no seams)",
                  {"maxRun": joints["maxRun"], "topRuns": joints["longestRuns"][:6]})
            tctx.close()
            ctx.close()

            report["pageErrors"] = errors[-10:]
            check(len(errors) == 0, "no page errors across probe", errors[-5:])
            browser.close()
    finally:
        try:
            srv.terminate()
            srv.wait(timeout=5)
        except Exception:
            try:
                srv.kill()
            except Exception:
                pass
        logf.close()

    report["checksTotal"] = len(CHECKS)
    report["checksFailed"] = len(FAILURES)
    raw_path = EV / "raw" / "probe_r04_02.json"
    raw_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"checksTotal": len(CHECKS), "checksFailed": len(FAILURES),
                      "failures": FAILURES[:12],
                      "raw": str(raw_path.relative_to(ROOT))},
                     ensure_ascii=False, indent=2))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
