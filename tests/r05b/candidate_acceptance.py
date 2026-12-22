#!/usr/bin/env python3
"""Independent R05B MOTION acceptance on the integrated candidate branch.

Read-only against candidate product files (served from --candidate). Writes
only to --out (normally this motion worktree evidence dir). Reuses the
existing fixture stand via tests/r05b/stand.py with candidate root; adds
candidate-specific controls (split mask attributes, absolute scroll surface,
S1-S6 probes, performance adaptation).
"""
from __future__ import annotations
import argparse
import json
import math
import pathlib
import sys
import time
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture_motion as cm  # noqa: E402
import pngutil  # noqa: E402
import bg_metrics  # noqa: E402
import roi_gate  # noqa: E402

CANDIDATE_DEFAULT = "/scratch/worktrees/b09e23f3a1543f6e/R05B-RELEASE-cfa0faf2c4a3-c6bea84d"

HIDE_MASKS = r"""
() => {
  if (window.__r05bSavedMasks) return;
  window.__r05bSavedMasks = [];
  const attrs = ['data-nc-scroll-mask','data-nc-scroll-mask-text','data-nc-scroll-mask-line','data-nc-scroll-mask-fill','data-nc-scroll-mask-graphic'];
  document.querySelectorAll(attrs.map(a=>'['+a+']').join(',')).forEach(el => {
    const saved = {};
    attrs.forEach(a => { if (el.hasAttribute(a)) { saved[a] = el.getAttribute(a); el.removeAttribute(a); } });
    if (Object.keys(saved).length) window.__r05bSavedMasks.push([el, saved]);
  });
  const out = document.querySelector('.nc-scroll-overlay');
  window.__r05bSavedOverlayVis = out ? out.style.visibility : null;
  if (out) out.style.visibility = 'hidden';
}
"""
RESTORE_MASKS = r"""
() => {
  (window.__r05bSavedMasks || []).forEach(([el, saved]) => {
    for (const [a,v] of Object.entries(saved)) { try { el.setAttribute(a, v); } catch(e) {} }
  });
  window.__r05bSavedMasks = null;
  const out = document.querySelector('.nc-scroll-overlay');
  if (out && window.__r05bSavedOverlayVis != null) out.style.visibility = window.__r05bSavedOverlayVis;
}
"""

DIAG = r"""
() => {
  const sc = window.NeuralScene && NeuralScene.current;
  const scroller = document.querySelector('main.scroll-area');
  const out = document.querySelector('.nc-scroll-overlay');
  const masks = Array.from(document.querySelectorAll('[data-nc-scroll-mask],[data-nc-scroll-mask-text],[data-nc-scroll-mask-line],[data-nc-scroll-mask-fill],[data-nc-scroll-mask-graphic]'));
  const app = document.querySelector('.app-shell');
  const maskInfo = masks.map(e => {
    const r = e.getBoundingClientRect();
    return {cls:String(e.className||e.tagName).slice(0,60), rect:[r.left,r.top,r.width,r.height],
            attrs:['text','line','fill','graphic'].filter(k=>e.hasAttribute('data-nc-scroll-mask-'+k)).map(k=>k+':'+e.getAttribute('data-nc-scroll-mask-'+k))};
  });
  const blocks = sc ? (sc._scrollBlocks || []).map(b => {
    const r = b.el && b.el.getBoundingClientRect ? b.el.getBoundingClientRect() : null;
    return {cls:String((b.el&&b.el.className)||'').slice(0,60), role:b.role||null,
      rect:r?[r.left,r.top,r.width,r.height]:null};
  }) : [];
  let cacheKeys = [];
  if (sc && sc._scrollCache) sc._scrollCache.forEach((v,k)=>{ cacheKeys.push(typeof k === 'string' ? k : String((k&&k.className)||k)); });
  return {
    scrollTop: scroller?scroller.scrollTop:0,
    scrollHeight: scroller?scroller.scrollHeight:null,
    clientHeight: scroller?scroller.clientHeight:null,
    overlay: out?{visibility:getComputedStyle(out).visibility, display:getComputedStyle(out).display,
      rect:(()=>{const r=out.getBoundingClientRect();return [r.left,r.top,r.width,r.height];})(),
      position:getComputedStyle(out).position, styleTop:out.style.top, w:out.width, h:out.height}:null,
    scrollEffect: app?app.getAttribute('data-scroll-effect'):null,
    masksCount: masks.length,
    masksSample: maskInfo.slice(0, 20),
    blockCount: blocks.length,
    blocksSample: blocks.slice(0, 10),
    cacheSize: cacheKeys.length,
    fxMetrics: sc && sc._fxMetrics ? Object.assign({}, sc._fxMetrics) : null,
    prepared: sc && sc._fxPreparedFrame ? {top:sc._fxPreparedFrame.top, surfaceDocTop:sc._fxPreparedFrame.surfaceDocTop,
      surfaceWidth:sc._fxPreparedFrame.surfaceWidth, surfaceHeight:sc._fxPreparedFrame.surfaceHeight,
      width:sc._fxPreparedFrame.width, height:sc._fxPreparedFrame.height, dpr:sc._fxPreparedFrame.dpr,
      layoutRevision:sc._fxPreparedFrame.layoutRevision, epoch:sc._fxPreparedFrame.epoch} : null,
    confirmed: sc && sc._fxConfirmedFrame ? {top:sc._fxConfirmedFrame.top,
      surfaceDocTop:sc._fxConfirmedFrame.surfaceDocTop, layoutRevision:sc._fxConfirmedFrame.layoutRevision,
      epoch:sc._fxConfirmedFrame.epoch} : null,
    layoutRevision: sc ? sc.layoutRevision : null,
    epoch: sc && sc.vendor ? sc.vendor.scrollEpoch : null,
    source: sc && sc.vendor && sc.vendor.scrollSource ? {w:sc.vendor.scrollSource.width,h:sc.vendor.scrollSource.height} : null,
    sourceAlpha: (() => {
      const src = sc && sc.vendor && sc.vendor.scrollSource;
      if (!src) return null;
      try {
        const c = document.createElement('canvas'); c.width = Math.min(120, src.width); c.height = Math.min(80, src.height);
        const cx = c.getContext('2d'); cx.drawImage(src, 0, 0, c.width, c.height);
        const d = cx.getImageData(0,0,c.width,c.height).data; let nz=0, op=0;
        for (let i=3;i<d.length;i+=4) { if (d[i] > 8) nz++; if (d[i] > 250) op++; }
        return {sampleNonZero: +(nz/(c.width*c.height)).toFixed(4), sampleOpaque: +(op/(c.width*c.height)).toFixed(4)};
      } catch(e) { return null; }
    })(),
  };
}
"""


def cand_pair(page):
    a = page.screenshot(type="png")
    page.evaluate(HIDE_MASKS)
    b = page.screenshot(type="png")
    page.evaluate(RESTORE_MASKS)
    return pngutil.decode_png_bytes(a), pngutil.decode_png_bytes(b)


def collect_text_targets(page, card_selectors):
    """Independent DOM targets: explicit card selectors + their leaf text lines."""
    return page.evaluate("""(cardSelectors) => {
      const scroller = document.querySelector('main.scroll-area');
      const sr = scroller.getBoundingClientRect();
      const out = [];
      const seen = new Set();
      const cards = [];
      for (const spec of cardSelectors) {
        let el = null;
        if (spec.selector) el = scroller.querySelector(spec.selector);
        if (!el && spec.textIncludes) {
          const matches = Array.from(scroller.querySelectorAll(spec.candidates || '.card, .status-activity, section'))
            .filter(e => (e.innerText || '').includes(spec.textIncludes));
          matches.sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
          el = matches[0] || null;
        }
        if (!el) continue;
        cards.push({spec, el});
      }
      function add(id, role, el) {
        if (!el || seen.has(id)) return;
        seen.add(id);
        const r = el.getBoundingClientRect();
        const clip = [Math.max(r.left, sr.left), Math.max(r.top, sr.top),
          Math.max(0, Math.min(r.right, sr.right) - Math.max(r.left, sr.left)),
          Math.max(0, Math.min(r.bottom, sr.bottom) - Math.max(r.top, sr.top))];
        out.push({id, role, rect:[r.left, r.top, r.width, r.height], clip,
          visible: clip[2] > 2 && clip[3] > 2,
          text: (el.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 56)});
      }
      for (const {spec, el} of cards) {
        const r = el.getBoundingClientRect();
        add('card:' + spec.id, 'card', el);
        // direct/leaf text elements with own visible text, independent of engine target list
        const leaves = Array.from(el.querySelectorAll('*')).filter(n => {
          const hasOwn = Array.from(n.childNodes).some(c => c.nodeType === 3 && /\\S/.test(c.nodeValue || ''));
          if (!hasOwn) return false;
          const rr = n.getBoundingClientRect();
          if (rr.width < 4 || rr.height < 4) return false;
          const cs = getComputedStyle(n);
          return cs.display !== 'none' && cs.visibility !== 'hidden' && Number(cs.opacity) > 0.05;
        }).slice(0, 30);
        leaves.forEach((n, idx) => add('line:' + spec.id + ':' + idx, 'text', n));
      }
      return {cards: cards.map(({spec, el}) => {
        const r = el.getBoundingClientRect();
        return {id: spec.id, rect:[r.left,r.top,r.width,r.height],
                text:(el.innerText||'').replace(/\\s+/g,' ').trim().slice(0,100)};
      }), targets: out, scroller:[sr.left,sr.top,sr.width,sr.height], scrollTop: scroller.scrollTop};
    }""", card_selectors)


def run_candidate_scroll(h, stand, out, route_key, frames_per_dir=None, step_px=None, start_px=None):
    conf = cm.SCROLL_ROUTE_CONF[route_key]
    specs = cm.TARGET_SPECS[route_key]
    default_frames = 20 if route_key == "modules" else conf.get("frames_per_dir", 16)
    frames_per_dir = frames_per_dir or default_frames
    step_px = step_px or conf.get("step_px", 32)
    if start_px is None:
        start_px = conf.get("start_px", 0)
    ctx = h.context()
    page, errs = h.boot(stand, ctx, conf["hash"], wait_ms=2400, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    base_snap = page.evaluate(cm.COLLECT_TARGETS_JS, specs)
    sr = base_snap["scroller"]
    crop_rect = [math.floor(sr[0]), math.floor(sr[1]), math.ceil(sr[2]), math.ceil(sr[3])]
    max_scroll = max(0, base_snap["scrollHeight"] - base_snap["clientHeight"])
    total = frames_per_dir * 2
    step = float(step_px)
    available = max(0.0, max_scroll - float(start_px))
    if frames_per_dir * step > available and available > 0:
        step = max(6.0, available / float(frames_per_dir))
    h_css = crop_rect[3]
    zone = cm.scroll_zone(h_css)
    positions = [min(max_scroll, start_px + i * step) for i in range(frames_per_dir)]
    positions += [min(max_scroll, start_px + (frames_per_dir - 1 - i) * step) for i in range(frames_per_dir)]
    ons, offs, tframes, dframes = [], [], [], []
    selected = {0, frames_per_dir - 1, total - 1}
    t0 = time.time()
    for fi, y in enumerate(positions):
        page.evaluate("(y)=>{const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop=y;}", y)
        page.wait_for_timeout(15)
        cm.step_vclock(page, 17)
        snap = page.evaluate(cm.COLLECT_TARGETS_JS, specs)
        diag = page.evaluate(DIAG)
        on, off = cand_pair(page)
        ca, _ = cm.crop_rgb(on, crop_rect)
        cb, _ = cm.crop_rgb(off, crop_rect)
        if ca is None or cb is None:
            continue
        ons.append(ca); offs.append(cb); tframes.append(snap); dframes.append(diag)
        if fi in selected:
            key = "f%02d" % fi
            cm.save_jpeg(out / "raw" / "frames" / ("cand_scroll_" + route_key) / (key + "_A.jpg"), on)
            cm.save_jpeg(out / "raw" / "frames" / ("cand_scroll_" + route_key) / (key + "_B_control.jpg"), off)
            if fi in {0, total - 1}:
                cm.save_jpeg(out / "raw" / "crops" / ("cand_scroll_%s_%s_A.jpg" % (route_key, key)), ca)
                cm.save_jpeg(out / "raw" / "crops" / ("cand_scroll_%s_%s_B.jpg" % (route_key, key)), cb)
    on_arr = np.stack(ons); off_arr = np.stack(offs)
    diff = np.max(np.abs(on_arr.astype(np.int16) - off_arr.astype(np.int16)), axis=-1)
    ids = {}
    for snap in tframes:
        for t in snap["targets"]:
            ids.setdefault(t["id"], {"id": t["id"], "role": t["role"], "sel": t["sel"],
                                     "text": t["text"], "tag": t["tag"]})
    report, coverage_all, insufficient, protected = {}, {}, [], {}
    T = len(on_arr)
    for tid, info in ids.items():
        masks = np.zeros((T, on_arr.shape[1], on_arr.shape[2]), bool)
        valid = np.zeros(T, bool)
        anc = 0
        for fi, snap in enumerate(tframes):
            t = next((x for x in snap["targets"] if x["id"] == tid), None)
            if not t or not t["visible"]: continue
            r = t["rect"]
            m = cm.rect_mask(on_arr.shape[1:3], r, (crop_rect[0], crop_rect[1]))
            masks[fi] = m
            rel_top = r[1] - crop_rect[1]; rel_bot = rel_top + r[3]
            in_zone = ((rel_top < zone["top_limit"] and rel_bot > 0) or
                       (rel_top < h_css and rel_bot > zone["bottom_start"]))
            if in_zone and int(m.sum()) >= 32: valid[fi] = True
            if t.get("ancestorMasked") or t.get("masked") or any(
                e.hasAttribute("data-nc-scroll-mask") for e in []):
                anc += 1
        idx = np.flatnonzero(valid)
        if info["role"] == "input":
            per = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
            protected[tid] = {"text": info["text"], "sel": info["sel"],
                              "peak_diff_ratio": round(float(per.max()) if len(per) else 0.0, 4),
                              "ok_no_effect_residue": bool(per.max() < 0.015) if len(per) else True}
            continue
        if len(idx) < 5:
            insufficient.append({"id": tid, "valid_frames": int(len(idx))})
            coverage_all[tid] = {"ok": False, "insufficient": True, "valid_frames": int(len(idx)),
                                 "text": info["text"], "role": info["role"]}
            continue
        try:
            ent = roi_gate.assess(on_arr, off_arr, {tid: masks}, {tid: valid})[tid]
        except AssertionError as e:
            insufficient.append({"id": tid, "reason": str(e)[:120]})
            coverage_all[tid] = {"ok": False, "insufficient": True, "text": info["text"]}
            continue
        ratio = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
        ent.update({"peak": round(float(ratio[idx].max()), 4), "text": info["text"],
                    "role": info["role"], "sel": info["sel"], "tag": info["tag"]})
        report[tid] = ent
        coverage_all[tid] = {"ok": bool(ent["ok"]), "hit": ent["hit"], "eligible": ent["eligible"],
                             "peak": ent["peak"], "run": ent["run"], "role": info["role"],
                             "text": info["text"], "sel": info["sel"]}
    # stale masks off-zone diagnostic per frame
    stale_masks_frames = 0
    for fi, d in enumerate(dframes):
        sr_top = crop_rect[1]; hh = crop_rect[3]
        top_zone = [sr_top - zone["pad"], sr_top + zone["top_limit"] + 20]
        bot_zone = [sr_top + hh - zone["top_limit"] - 20, sr_top + hh + zone["pad"]]
        for m in d.get("masksSample", []):
            r = m["rect"]
            ry0, ry1 = r[1], r[1] + r[3]
            hits_top = ry0 < top_zone[1] and ry1 > top_zone[0]
            hits_bot = ry0 < bot_zone[1] and ry1 > bot_zone[0]
            if not (hits_top or hits_bot):
                stale_masks_frames += 1
                break
    result = {
        "scenario": "candidate_scroll_" + route_key, "route": conf["hash"],
        "candidate_head": cm.git_rev(h.root), "at": cm.now_iso(),
        "viewport": cm.DEFAULT_VIEWPORT, "dpr": 1,
        "frames": T, "duration_s": round(time.time() - t0, 1),
        "roi_gate_all_ok": bool(report) and not insufficient and all(v.get("ok") for v in report.values()),
        "roi_report": report, "coverage_all": coverage_all,
        "protected_controls": protected, "insufficient": insufficient,
        "diagnostics": {
            "frames": [{"scrollTop": d["scrollTop"], "masks": d["masksCount"],
                         "overlay": d["overlay"]["visibility"] if d["overlay"] else None,
                         "prepared_top": d["prepared"]["top"] if d["prepared"] else None,
                         "confirmed_top": d["confirmed"]["top"] if d["confirmed"] else None,
                         "layoutRevision": d["layoutRevision"], "epoch": d["epoch"],
                         "blockCount": d["blockCount"], "cacheSize": d["cacheSize"],
                         "source": d["source"], "sourceAlpha": d["sourceAlpha"],
                         "fxMetrics": d["fxMetrics"]} for d in dframes],
            "stale_mask_frames": stale_masks_frames,
            "errors": errs[:10],
        },
        "note": "Independent explicit DOM targets before masks; A normal, B overlay "
                "hidden + all data-nc-scroll-mask* attrs removed (same DOM/position).",
    }
    cov_path = out / "coverage_candidate.json"
    cov = {}
    if cov_path.exists():
        try: cov = json.loads(cov_path.read_text(encoding="utf-8"))
        except Exception: cov = {}
    cov.update({"candidate_head": cm.git_rev(h.root), "at": cm.now_iso(),
                "scroll_" + route_key: result})
    cm.write_json(cov_path, cov)
    ctx.close()
    return result


S1_CARD_SPECS = [
    {"id": "activity", "selector": ".status-activity"},
    {"id": "keys", "textIncludes": "Доступность ключей",
     "candidates": ".status-grid > .card, .status-grid > section"},
    {"id": "random", "textIncludes": "Источник случайности",
     "candidates": ".status-grid > .card, .status-grid > section"},
    {"id": "qnd", "textIncludes": "Квантовая недетерминистика",
     "candidates": ".status-grid > .card, .status-grid > section"},
]
S1_POSITIONS = ([4350 + 32 * i for i in range(29)] +
                [300, 5000, 4500, 5060])


def _luma(img):
    return bg_metrics.luminance(img)


def template_corr(template: np.ndarray, target: np.ndarray) -> float:
    """Normalized cross-correlation of a binary ink template within target ROI.
    Slides template over target and returns max Pearson correlation."""
    th, tw = template.shape
    res = target.astype(np.float64)
    if res.shape[0] < th or res.shape[1] < tw:
        return 0.0
    t = template.astype(np.float64)
    t = t - t.mean()
    tn = float(np.sqrt((t * t).sum()))
    if tn <= 1e-6:
        return 0.0
    best = 0.0
    step = max(1, min(tw, th) // 8)
    hh = res.shape[0] - th + 1
    ww = res.shape[1] - tw + 1
    for y in range(0, max(1, hh), step):
        for x in range(0, max(1, ww), step):
            win = res[y:y + th, x:x + tw]
            w = win - win.mean()
            wn = float(np.sqrt((w * w).sum()))
            if wn <= 1e-6:
                continue
            c = float((t * w).sum() / (tn * wn))
            if c > best:
                best = c
    return round(best, 3)


def run_s1(h, stand, out, positions=None, mutation_scene_body=None, label="product"):
    positions = positions or S1_POSITIONS
    ctx = h.context()
    if mutation_scene_body is None:
        page, errs = h.boot(stand, ctx, "#/", wait_ms=2600, wait_cache=True, clock=True)
    else:
        page = ctx.new_page()
        errs = h.page_errors(page, "s1-" + label)
        page.route("**/static/neural/neural-scene.js*", lambda r: r.fulfill(
            status=200, content_type="application/javascript; charset=utf-8",
            body=mutation_scene_body))
        page.goto(stand.url("#/"), wait_until="domcontentloaded")
        page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
        page.wait_for_timeout(2600)
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current;
              return sc && sc._scrollCache && sc._scrollCache.size >= 2; }""", timeout=8000)
        except Exception:
            pass
        cm.install_vclock(page); cm.step_vclock(page, 40)
    cm.add_measure_style(page)
    base = collect_text_targets(page, S1_CARD_SPECS)
    sr = base["scroller"]
    crop_rect = [math.floor(sr[0]), math.floor(sr[1]), math.ceil(sr[2]), math.ceil(sr[3])]
    h_css = crop_rect[3]
    zone = cm.scroll_zone(h_css)
    # Native anchoring before JS frame: overlay is child of scroller and must move
    # by the same delta as a real card on synchronous scrollTop change.
    anchor = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      const out = document.querySelector('.nc-scroll-overlay');
      const card = document.querySelector('.status-activity');
      m.scrollTop = 4600;
      const o1 = out.getBoundingClientRect(), c1 = card.getBoundingClientRect(), m1 = m.getBoundingClientRect();
      m.scrollTop = 4000;
      const o2 = out.getBoundingClientRect(), c2 = card.getBoundingClientRect(), m2 = m.getBoundingClientRect();
      return {dOverlayViewport: o2.top - o1.top, dCardViewport: c2.top - c1.top,
              dOverlayRelScroller: (o2.top - m2.top) - (o1.top - m1.top),
              position: getComputedStyle(out).position,
              childOfScroller: out.parentElement === m,
              scrollHeightBefore: m.scrollHeight, clientHeight: m.clientHeight};
    }""")
    anchor["ok"] = (abs(anchor["dOverlayViewport"] - anchor["dCardViewport"]) <= 0.5 and
                    anchor["position"] == "absolute" and anchor["childOfScroller"])
    ons, offs, tframes, dframes = [], [], [], []
    saved = {}
    for fi, y in enumerate(positions):
        page.evaluate("(y)=>{const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop=y;}", y)
        page.wait_for_timeout(8)
        cm.step_vclock(page, 17)
        snap = collect_text_targets(page, S1_CARD_SPECS)
        diag = page.evaluate(DIAG)
        on, off = cand_pair(page)
        ca, _ = cm.crop_rgb(on, crop_rect); cb, _ = cm.crop_rgb(off, crop_rect)
        ons.append(ca); offs.append(cb); tframes.append(snap); dframes.append(diag)
        if fi in (0, 4, 8, 12, 16, 20, 24, 28, 29, 31):
            key = "f%02d" % fi
            cm.save_jpeg(out / "raw" / "frames" / "s1" / (key + "_A.jpg"), on)
            cm.save_jpeg(out / "raw" / "frames" / "s1" / (key + "_B_control.jpg"), off)
            saved[fi] = (on, off, snap)
    on_arr = np.stack(ons); off_arr = np.stack(offs)
    diff = np.max(np.abs(on_arr.astype(np.int16) - off_arr.astype(np.int16)), axis=-1)
    all_ids = {}
    for snap in tframes:
        for t in snap["targets"]:
            all_ids.setdefault(t["id"], t)
    report, coverage_all, insufficient = {}, {}, []
    T = len(on_arr)
    for tid, info in all_ids.items():
        if info["role"] != "text":
            continue
        masks = np.zeros((T, on_arr.shape[1], on_arr.shape[2]), bool)
        valid = np.zeros(T, bool)
        for fi, snap in enumerate(tframes):
            t = next((x for x in snap["targets"] if x["id"] == tid), None)
            if not t or not t["visible"]: continue
            r = t["rect"]
            m = cm.rect_mask(on_arr.shape[1:3], r, (crop_rect[0], crop_rect[1]))
            masks[fi] = m
            rel_top = r[1] - crop_rect[1]; rel_bot = rel_top + r[3]
            in_zone = ((rel_top < zone["top_limit"] and rel_bot > 0) or
                       (rel_top < h_css and rel_bot > zone["bottom_start"]))
            if in_zone and int(m.sum()) >= 32: valid[fi] = True
        idx = np.flatnonzero(valid)
        if len(idx) < 5:
            insufficient.append({"id": tid, "valid_frames": int(len(idx))})
            coverage_all[tid] = {"ok": False, "insufficient": True, "text": info["text"]}
            continue
        try:
            ent = roi_gate.assess(on_arr, off_arr, {tid: masks}, {tid: valid})[tid]
        except AssertionError as e:
            insufficient.append({"id": tid, "reason": str(e)[:120]})
            coverage_all[tid] = {"ok": False, "insufficient": True, "text": info["text"]}
            continue
        ratio = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
        ent.update({"peak": round(float(ratio[idx].max()), 4), "text": info["text"],
                    "role": info["role"]})
        report[tid] = ent
        coverage_all[tid] = {"ok": bool(ent["ok"]), "hit": ent["hit"], "eligible": ent["eligible"],
                             "peak": ent["peak"], "run": ent["run"], "text": info["text"]}
    # Stale masks outside active envelopes
    stale_frames = 0
    for d in dframes:
        sr_top = crop_rect[1]
        top_zone = [sr_top - zone["pad"], sr_top + zone["top_limit"] + 20]
        bot_zone = [sr_top + h_css - zone["top_limit"] - 20, sr_top + h_css + zone["pad"]]
        for m in d.get("masksSample", []):
            r = m["rect"]; ry0, ry1 = r[1], r[1] + r[3]
            if not ((ry0 < top_zone[1] and ry1 > top_zone[0]) or
                    (ry0 < bot_zone[1] and ry1 > bot_zone[0])):
                stale_frames += 1; break
    # Foreign/duplicate template check on selected frames:
    # native ink template derived from control B vs B-with-letters-hidden;
    # search for that glyph shape in A-B change inside the adjacent random card.
    foreign = []
    for fi, (on, off, snap) in saved.items():
        cards = {c["id"]: c for c in snap["cards"]}
        if "keys" not in cards or "random" not in cards:
            continue
        keys_r = cards["keys"]["rect"]; rand_r = cards["random"]["rect"]
        key_leaves = [t for t in snap["targets"] if t["id"].startswith("line:keys:") and t["visible"]]
        if not key_leaves:
            continue
        def leaf_rank(t):
            r = t["rect"]
            return (2 if "Доступность" in t["text"] else (1 if len(t["text"]) > 6 else 0), r[2] * r[3])
        leaf = max(key_leaves, key=leaf_rank)
        lr = leaf["rect"]
        x0 = int(max(0, math.floor(lr[0]))); y0 = int(math.floor(lr[1]))
        x1 = int(min(off.shape[1], math.ceil(lr[0] + lr[2]))); y1 = int(min(off.shape[0], math.ceil(lr[1] + lr[3])))
        if x1 <= x0 or y1 <= y0:
            continue
        # B with letters hidden (test-only style; no DOM mutation)
        page.evaluate("""() => {
          let st=document.getElementById('r05b-s1-hide-letters');
          if(!st){ st=document.createElement('style'); st.id='r05b-s1-hide-letters';
            st.textContent='body :not(.msr):not(svg):not(svg *):not(canvas) { color:transparent!important; -webkit-text-fill-color:transparent!important; text-shadow:none!important; } .msr, .msr * { color:#d6deec!important; } svg { color:#d6deec!important; }';
            document.head.appendChild(st); }
        }""")
        page.evaluate(HIDE_MASKS)
        bnl = pngutil.decode_png_bytes(page.screenshot(type="png"))
        page.evaluate(RESTORE_MASKS)
        page.evaluate("() => { const st=document.getElementById('r05b-s1-hide-letters'); if(st) st.remove(); }")
        b_l = _luma(off[y0:y1, x0:x1])
        bnl_l = _luma(bnl[y0:y1, x0:x1])
        ink = (np.abs(b_l - bnl_l) >= 10).astype(np.float64)
        if ink.sum() < 100:
            continue
        ys, xs = np.where(ink > 0)
        tmpl = ink[ys.min():ys.max()+1, xs.min():xs.max()+1]
        if tmpl.shape[0] < 5 or tmpl.shape[1] < 12:
            continue
        # search foreign random card in A-B change signal (positive brightness)
        rx0 = int(max(0, math.floor(rand_r[0]))); ry0 = int(math.floor(rand_r[1]))
        rx1 = int(min(on.shape[1], math.ceil(rand_r[0] + rand_r[2]))); ry1 = int(min(on.shape[0], math.ceil(rand_r[1] + rand_r[3])))
        sig = (_luma(on[ry0:ry1, rx0:rx1]) - _luma(off[ry0:ry1, rx0:rx1]))
        c_foreign = template_corr(tmpl, sig)
        # positive control in own keys leaf: A-B change should contain own glyph
        own_sig = (_luma(on[y0:y1, x0:x1]) - _luma(off[y0:y1, x0:x1]))
        c_own = template_corr(tmpl, own_sig)
        foreign.append({"frame": fi, "keys_leaf": leaf["text"], "ink_px": int(ink.sum()),
                        "own_corr": c_own, "foreign_change_corr": c_foreign,
                        "threshold": 0.45})
    geom_mismatch = []
    for fi, d in enumerate(dframes):
        top = d["scrollTop"]
        active_visual = (d.get("masksCount", 0) > 0 or
                         (d.get("confirmed") is not None) or
                         (d.get("overlay") and d["overlay"].get("visibility") == "visible"))
        if not active_visual:
            continue
        for name in ("prepared", "confirmed"):
            g = d.get(name)
            if g is not None and abs(float(g.get("top", top)) - float(top)) > 0.75:
                geom_mismatch.append({"frame": fi, "scrollTop": top, "which": name, "top": g.get("top")})
    s1_ok = (anchor["ok"] and bool(report) and not insufficient and
             all(v.get("ok") for v in coverage_all.values()) and
             (not foreign or all(f["foreign_change_corr"] < 0.45 for f in foreign)) and
             stale_frames == 0)
    result = {
        "scenario": "S1_rapid_reverse_status_adjacent_cards", "label": label,
        "candidate_head": cm.git_rev(h.root), "at": cm.now_iso(),
        "positions": positions, "anchoring": anchor,
        "roi_gate_all_ok": bool(report) and not insufficient and all(v.get("ok") for v in report.values()),
        "coverage_all_ok": all(v.get("ok") for v in coverage_all.values()) and not insufficient,
        "failed_targets": [k for k, v in coverage_all.items() if not v.get("ok")],
        "insufficient": insufficient,
        "coverage": coverage_all,
        "foreign_template_check": foreign,
        "foreign_ok": all(f["foreign_change_corr"] < 0.45 for f in foreign) if foreign else None,
        "stale_mask_frames": stale_frames,
        "geometry_mismatch": geom_mismatch,
        "geometry_ok": len(geom_mismatch) == 0,
        "ok": bool(s1_ok and len(geom_mismatch) == 0 and anchor["ok"]),
        "diagnostics": [{"fi": fi, "scrollTop": d["scrollTop"],
                         "overlay": d["overlay"], "masks": d["masksCount"],
                         "prepared": d["prepared"], "confirmed": d["confirmed"],
                         "layoutRevision": d["layoutRevision"], "sourceAlpha": d["sourceAlpha"]}
                        for fi, d in enumerate(dframes)],
        "errors": errs[:10],
    }
    cm.write_json(out / ("s1_%s.json" % label), result)
    ctx.close()
    return result


S2_INJECT = r"""
() => {
  const main = document.querySelector('main.scroll-area');
  const catalog = main.querySelector('.module-catalog') || main;
  function makeGroup(tag) {
    const g = document.createElement('div');
    g.setAttribute('data-r05b-s2', tag);
    g.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px;align-items:center;width:100%;margin:10px 0;padding:6px;';
    g.innerHTML =
      '<div data-s2="line" style="width:150px;height:26px;border:2px solid rgb(0,255,0);background:transparent"></div>' +
      '<div data-s2="fill" style="width:110px;height:16px;background:rgb(255,0,0)"></div>' +
      '<div data-s2="grad" style="width:150px;height:12px;background:linear-gradient(90deg, rgb(0,120,255), rgb(255,200,0))"></div>' +
      '<div data-s2="radial" style="width:18px;height:18px;background:radial-gradient(circle, rgb(255,255,0), rgb(0,0,0))"></div>' +
      '<span data-s2="toggle" class="ctl-toggle__track" style="display:block;width:44px;height:24px;background:rgb(0,128,0);border:2px solid rgb(255,255,0)"></span>' +
      '<div data-s2="cell" class="viz-heat__cell viz-heat__cell--l4" style="display:block;width:24px;height:24px;background-color:rgb(139,111,232)"></div>' +
      '<svg data-s2="svg" width="36" height="36" viewBox="0 0 24 24" style="display:block"><circle cx="10" cy="10" r="8" fill="#ff00ff"></circle><path d="M3 21 L21 3" fill="none" stroke="#00ffff" stroke-width="2"></path></svg>' +
      '<canvas data-s2="canvas" data-fx-safe-canvas width="40" height="28" style="display:block"></canvas>' +
      '<canvas data-s2="privcanvas" width="40" height="28" style="display:block"></canvas>' +
      '<div data-s2="text" style="width:160px;height:20px;font:15px/20px system-ui,sans-serif">Скрытые буквы</div>';
    const cv = g.querySelector('[data-s2="canvas"]'); const cx = cv.getContext('2d');
    cx.fillStyle = '#00ff00'; cx.fillRect(4, 4, 32, 20);
    const pv = g.querySelector('[data-s2="privcanvas"]'); const px = pv.getContext('2d');
    px.fillStyle = '#00ffff'; px.fillRect(0, 0, 40, 28);
    return g;
  }
  const gTop = makeGroup('top');
  const gBottom = makeGroup('bottom');
  catalog.insertBefore(gTop, catalog.firstChild);
  catalog.appendChild(gBottom);
  let st = document.getElementById('r05b-s2-hide-letters');
  if (!st) {
    st = document.createElement('style'); st.id = 'r05b-s2-hide-letters';
    st.textContent = 'body :not(.msr):not(svg):not(svg *):not(canvas) { color: transparent !important; -webkit-text-fill-color: transparent !important; text-shadow: none !important; } ' +
      '.msr, .msr * { color: #d6deec !important; -webkit-text-fill-color: currentColor !important; } svg { color: #d6deec !important; }';
    document.head.appendChild(st);
  }
  return true;
}
"""

S2_TARGETS_JS = r"""
(tag) => {
  const g = document.querySelector('[data-r05b-s2="' + tag + '"]');
  if (!g) return [];
  const main = document.querySelector('main.scroll-area');
  const sr = main.getBoundingClientRect();
  const items = [
    ['line','[data-s2="line"]'], ['fill','[data-s2="fill"]'], ['grad','[data-s2="grad"]'],
    ['radial','[data-s2="radial"]'], ['toggle','[data-s2="toggle"]'], ['cell','[data-s2="cell"]'],
    ['svg_circle','svg circle'], ['svg_path','svg path'], ['canvas','[data-s2="canvas"]'],
    ['privcanvas','[data-s2="privcanvas"]'], ['text','[data-s2="text"]']
  ];
  return items.map(([name, sel]) => {
    const el = g.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const clip = [Math.max(r.left, sr.left), Math.max(r.top, sr.top),
      Math.max(0, Math.min(r.right, sr.right) - Math.max(r.left, sr.left)),
      Math.max(0, Math.min(r.bottom, sr.bottom) - Math.max(r.top, sr.top))];
    return {id: tag + '.' + name, name, group: tag, rect:[r.left,r.top,r.width,r.height],
      clip, visible: clip[2] > 2 && clip[3] > 2};
  }).filter(Boolean);
}
"""

S2_ATTRS_JS = r"""
() => {
  const gs = Array.from(document.querySelectorAll('[data-r05b-s2]'));
  const out = {};
  for (const g of gs) {
    const tag = g.getAttribute('data-r05b-s2');
    for (const el of g.querySelectorAll('[data-s2]')) {
      out[tag + '.' + el.getAttribute('data-s2')] = {
        attrs: [...el.attributes].filter(a => a.name.startsWith('data-nc-scroll-mask'))
          .map(a => a.name + '=' + a.value),
        tag: el.tagName
      };
    }
    const svg = g.querySelector('svg');
    if (svg) {
      out[tag + '.svg_circle'] = {attrs:[...svg.querySelector('circle').attributes]
        .filter(a=>a.name.startsWith('data-nc-scroll-mask')).map(a=>a.name+'='+a.value), tag:'circle'};
      out[tag + '.svg_path'] = {attrs:[...svg.querySelector('path').attributes]
        .filter(a=>a.name.startsWith('data-nc-scroll-mask')).map(a=>a.name+'='+a.value), tag:'path'};
    }
  }
  return out;
}
"""


def run_s2(h, stand, out, mutation_scene_body=None, label="product"):
    ctx = h.context()
    if mutation_scene_body is None:
        page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2300, clock=True)
    else:
        page = ctx.new_page()
        errs = h.page_errors(page, "s2-" + label)
        page.route("**/static/neural/neural-scene.js*", lambda r: r.fulfill(
            status=200, content_type="application/javascript; charset=utf-8",
            body=mutation_scene_body))
        page.goto(stand.url("#/modules"), wait_until="domcontentloaded")
        page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
        page.wait_for_timeout(2300)
        cm.install_vclock(page)
        cm.step_vclock(page, 40)
    cm.add_measure_style(page)
    page.evaluate(S2_INJECT)
    # let MutationObserver/invalidation settle on virtual clock
    page.wait_for_timeout(80)
    cm.step_vclock(page, 250)
    sr = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return {rect:[r.left,r.top,r.width,r.height], scrollHeight:m.scrollHeight, clientHeight:m.clientHeight}; }""")
    crop_rect = [math.floor(sr["rect"][0]), math.floor(sr["rect"][1]),
                 math.ceil(sr["rect"][2]), math.ceil(sr["rect"][3])]
    h_css = crop_rect[3]
    zone = cm.scroll_zone(h_css)
    frames_on, frames_off, frames_targets = [], [], []
    meta = []
    selected_frames = {}
    for tag in ("top", "bottom"):
        doc_y = page.evaluate("""(tag) => {
          const m=document.querySelector('main.scroll-area');
          const g=document.querySelector('[data-r05b-s2="' + tag + '"]');
          const mr=m.getBoundingClientRect(), gr=g.getBoundingClientRect();
          const docTop = gr.top - mr.top + m.scrollTop;
          const desired = tag === 'top' ? 26 : (m.clientHeight - Math.min(m.clientHeight*0.32, Math.max(88, Math.min(196, m.clientHeight*0.23))) - 34);
          m.scrollTop = Math.max(0, docTop - desired);
          return {scrollTop:m.scrollTop, docTop, desired};
        }""", tag)
        page.wait_for_timeout(20)
        cm.step_vclock(page, 80)
        # Synchronize on a confirmed active frame (masks visible) before
        # sampling S2 graphics; programmatic scrollTop triggers an async scroll
        # event and an unconfirmed overlay-without-masks frame is not the S2
        # active-window measurement target.
        for _w in range(10):
            if page.evaluate("""() => { const o=document.querySelector('.nc-scroll-overlay');
              return document.querySelectorAll('[data-nc-scroll-mask]').length > 0 &&
                     o && getComputedStyle(o).visibility === 'visible'; }"""):
                break
            page.wait_for_timeout(10)
            cm.step_vclock(page, 17)
        for k in range(7):
            cm.step_vclock(page, 17)
            snap = page.evaluate(S2_TARGETS_JS, tag)
            diag = page.evaluate(DIAG)
            on, off = cand_pair(page)
            ca, _ = cm.crop_rgb(on, crop_rect); cb, _ = cm.crop_rgb(off, crop_rect)
            if ca is None: continue
            frames_on.append(ca); frames_off.append(cb)
            frames_targets.append(snap)
            meta.append({"group": tag, "k": k, "scrollTop": diag["scrollTop"],
                         "overlay": diag["overlay"]["visibility"] if diag["overlay"] else None,
                         "masks": diag["masksCount"], "sourceAlpha": diag["sourceAlpha"]})
            if k == 3:
                selected_frames[tag] = (on, off, snap)
                if 'attrs_by_group' not in locals():
                    attrs_by_group = {}
                attrs_by_group.update({k:v for k,v in page.evaluate(S2_ATTRS_JS).items() if k.startswith(tag + '.')})
                cm.save_jpeg(out / "raw" / "frames" / "s2" / ("%s_%s_A.jpg" % (label, tag)), on)
                cm.save_jpeg(out / "raw" / "frames" / "s2" / ("%s_%s_B_control.jpg" % (label, tag)), off)
    attrs = attrs_by_group if 'attrs_by_group' in locals() else page.evaluate(S2_ATTRS_JS)
    on_arr = np.stack(frames_on); off_arr = np.stack(frames_off)
    diff = np.max(np.abs(on_arr.astype(np.int16) - off_arr.astype(np.int16)), axis=-1)
    ids = {}
    for snap in frames_targets:
        for t in snap: ids.setdefault(t["id"], t)
    report, coverage, insufficient = {}, {}, []
    T = len(on_arr)
    for tid, info in ids.items():
        masks = np.zeros((T, on_arr.shape[1], on_arr.shape[2]), bool)
        valid = np.zeros(T, bool)
        for fi, snap in enumerate(frames_targets):
            t = next((x for x in snap if x["id"] == tid), None)
            if not t or not t["visible"]: continue
            r = t["rect"]
            m = cm.rect_mask(on_arr.shape[1:3], r, (crop_rect[0], crop_rect[1]))
            masks[fi] = m
            rel_top = r[1] - crop_rect[1]; rel_bot = rel_top + r[3]
            in_zone = ((rel_top < zone["top_limit"] and rel_bot > 0) or
                       (rel_top < h_css and rel_bot > zone["bottom_start"]))
            if in_zone and int(m.sum()) >= 32: valid[fi] = True
        idx = np.flatnonzero(valid)
        if len(idx) < 5:
            insufficient.append({"id": tid, "valid_frames": int(len(idx))})
            coverage[tid] = {"ok": False, "insufficient": True}
            continue
        try:
            ent = roi_gate.assess(on_arr, off_arr, {tid: masks}, {tid: valid})[tid]
        except AssertionError as e:
            insufficient.append({"id": tid, "reason": str(e)[:120]})
            coverage[tid] = {"ok": False, "insufficient": True}
            continue
        ratio = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
        ent["peak"] = round(float(ratio[idx].max()), 4)
        report[tid] = ent
        coverage[tid] = {"ok": bool(ent["ok"]), "hit": ent["hit"], "eligible": ent["eligible"],
                         "peak": ent["peak"], "run": ent["run"], "group": info["group"], "name": info["name"]}
    graphics_required = ["line", "fill", "grad", "radial", "toggle", "cell", "svg_circle", "svg_path", "canvas"]
    graphics_fail = [k for k, v in coverage.items()
                     if v.get("name") in graphics_required and not v.get("ok")]
    text_control_fail = [k for k, v in coverage.items()
                         if v.get("name") in ("text", "privcanvas") and v.get("peak", 0) >= 0.015]
    attr_checks = {}
    for g in ("top", "bottom"):
        attr_checks[g] = {}
        for name in ["line", "fill", "grad", "radial", "toggle", "cell", "svg_circle", "svg_path", "canvas", "text", "privcanvas"]:
            attr_checks[g][name] = attrs.get(g + "." + name, {})
    attr_fail = []
    for g in ("top", "bottom"):
        a = attr_checks[g]
        if not any(x.startswith("data-nc-scroll-mask-line") for x in a.get("line", {}).get("attrs", [])): attr_fail.append(g + ".line")
        if not any(x.startswith("data-nc-scroll-mask-fill") for x in a.get("fill", {}).get("attrs", [])): attr_fail.append(g + ".fill")
        if not any(x.startswith("data-nc-scroll-mask-fill") for x in a.get("toggle", {}).get("attrs", [])): attr_fail.append(g + ".toggle.fill")
        if not any(x.startswith("data-nc-scroll-mask-line") for x in a.get("toggle", {}).get("attrs", [])): attr_fail.append(g + ".toggle.line")
        if not any(x.startswith("data-nc-scroll-mask-fill") for x in a.get("svg_circle", {}).get("attrs", [])): attr_fail.append(g + ".svg_circle")
        if not any(x.startswith("data-nc-scroll-mask-line") for x in a.get("svg_path", {}).get("attrs", [])): attr_fail.append(g + ".svg_path")
        if not any(x.startswith("data-nc-scroll-mask-graphic") for x in a.get("canvas", {}).get("attrs", [])): attr_fail.append(g + ".canvas")
    result = {
        "scenario": "S2_no_letters_graphics_both_zones", "label": label,
        "candidate_head": cm.git_rev(h.root), "at": cm.now_iso(),
        "passed": (not graphics_fail and not text_control_fail and not insufficient),
        "graphics_fail": graphics_fail, "text_or_private_control_fail": text_control_fail,
        "insufficient": insufficient, "coverage": coverage, "roi_report": report,
        "dom_mask_attr_fail": attr_fail, "dom_mask_attrs": attr_checks,
        "frames_meta": meta, "errors": errs[:10],
        "note": "Letters hidden via test-only CSS (icons .msr kept); real candidate engine "
                "must move lines/fills/toggles/heat cell/SVG/safe canvas in both zones. "
                "Hidden text and arbitrary private canvas must not be captured.",
    }
    cm.write_json(out / ("s2_%s.json" % label), result)
    ctx.close()
    return result


def coverage_snapshot(page, specs, crop_rect):
    snap = page.evaluate(cm.COLLECT_TARGETS_JS, specs)
    diag = page.evaluate(DIAG)
    on, off = cand_pair(page)
    ca, _ = cm.crop_rgb(on, crop_rect); cb, _ = cm.crop_rgb(off, crop_rect)
    if ca is None:
        return {"error": "crop_missing"}
    diff = np.max(np.abs(ca.astype(np.int16) - cb.astype(np.int16)), axis=-1)
    h_css = crop_rect[3]; zone = cm.scroll_zone(h_css)
    covered = []
    for t in snap["targets"]:
        if not t["visible"] or t["role"] == "input": continue
        r = t["rect"]
        m = cm.rect_mask(ca.shape[:2], r, (crop_rect[0], crop_rect[1]))
        area = int(m.sum())
        if area < 32: continue
        rel_top = r[1] - crop_rect[1]; rel_bot = rel_top + r[3]
        in_zone = ((rel_top < zone["top_limit"] and rel_bot > 0) or
                   (rel_top < h_css and rel_bot > zone["bottom_start"]))
        if not in_zone: continue
        ratio = float(((diff >= 12) & m).sum() / area)
        covered.append({"id": t["id"], "role": t["role"], "text": t["text"][:32],
                        "ratio": round(ratio, 4), "hit": ratio >= 0.015})
    return {
        "scrollTop": snap["scrollTop"], "masks": diag["masksCount"],
        "overlay": diag["overlay"]["visibility"] if diag["overlay"] else None,
        "scrollEffect": diag["scrollEffect"], "sourceAlpha": diag["sourceAlpha"],
        "blockCount": diag["blockCount"], "cacheSize": diag["cacheSize"],
        "fxMetrics": diag["fxMetrics"],
        "targets": covered, "hits": sum(1 for x in covered if x["hit"]),
        "eligible": len(covered),
        "max_ratio": max([x["ratio"] for x in covered] or [0]),
    }


def scroll_top_now(page):
    return float(page.evaluate("() => document.querySelector('main.scroll-area').scrollTop") or 0)


def wait_until_scrolled(page, prev_top, timeout_ms=1500):
    t0 = time.time()
    while (time.time() - t0) * 1000 < timeout_ms:
        page.wait_for_timeout(10)
        try:
            cur = scroll_top_now(page)
        except Exception:
            cur = prev_top
        if abs(cur - prev_top) > 0.5:
            return True
    return False


def step_until_scroll_active(page, max_steps=6):
    for _ in range(max_steps):
        cm.step_vclock(page, 17)
        ok = page.evaluate("""() => {
          const o=document.querySelector('.nc-scroll-overlay');
          return document.querySelectorAll('[data-nc-scroll-mask]').length > 0 &&
                 o && getComputedStyle(o).visibility === 'visible';
        }""")
        if ok:
            return True
        page.wait_for_timeout(5)
    return False


def wheel_active(page, dy, attempts=2):
    prev = scroll_top_now(page)
    for _ in range(attempts):
        page.mouse.wheel(0, dy)
        if wait_until_scrolled(page, prev):
            break
    page.wait_for_timeout(10)
    return step_until_scroll_active(page)


def run_s3(h, stand, out):
    result = {"scenario": "S3_cold_delay_reverse_section_switch", "candidate_head": cm.git_rev(h.root),
              "at": cm.now_iso()}
    specs = cm.TARGET_SPECS["status"]
    # Cold wheel
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=0, clock=True)
    cm.add_measure_style(page)
    page.wait_for_function("""() => { const m=document.querySelector('main.scroll-area');
      return m && m.scrollHeight > m.clientHeight + 100; }""", timeout=8000)
    r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
      return {x:rr.left+rr.width/2, y:rr.top+rr.height/2}; }""")
    page.mouse.move(r["x"], r["y"])
    wheel_active(page, 420)
    crop = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.width), Math.ceil(r.height)]; }""")
    cold = coverage_snapshot(page, specs, crop)
    cm.step_vclock(page, 900)
    cold_settled = page.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      effect:document.querySelector('.app-shell').hasAttribute('data-scroll-effect')})""")
    result["cold_first_wheel"] = {
        "coverage": cold, "settled_after_virtual_900ms": cold_settled,
        "ok": bool(cold.get("scrollTop", 0) > 0 and cold.get("masks", 0) > 0 and
                   cold.get("overlay") == "visible" and cold.get("hits", 0) > 0 and
                   cold_settled["masks"] == 0 and cold_settled["overlay"] == "hidden"),
    }
    ctx.close()
    # Warm comparison
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=2400, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
      return {x:rr.left+rr.width/2, y:rr.top+rr.height/2}; }""")
    page.mouse.move(r["x"], r["y"])
    wheel_active(page, 420)
    crop2 = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.width), Math.ceil(r.height)]; }""")
    warm = coverage_snapshot(page, specs, crop2)
    cm.step_vclock(page, 900)
    warm_settled = page.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})()})""")
    result["warm_wheel"] = {"coverage": warm, "settled_after_virtual_900ms": warm_settled,
        "ok": bool(warm.get("scrollTop", 0) > 0 and warm.get("masks", 0) > 0 and
                   warm.get("overlay") == "visible" and warm.get("hits", 0) > 0 and
                   warm_settled["masks"] == 0 and warm_settled["overlay"] == "hidden")}
    ctx.close()
    # Delayed snapshot + reverse + section switch (virtual clock stable pairs)
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=1600, clock=True)
    cm.add_measure_style(page)
    page.evaluate("""() => {
      const sc = NeuralScene.current;
      const orig = window.NeuralVendor.snapshot;
      window.__r05bDelay = {calls: 0, released: 0, oldCanvases: [], release: null};
      window.NeuralVendor.snapshot = function(el, opts) {
        window.__r05bDelay.calls++;
        return orig.call(this, el, opts).then(c => new Promise(resolve => {
          if (c) { c.__r05bOld = true; window.__r05bDelay.oldCanvases.push(c); }
          window.__r05bDelay.release = () => {
            if (window.__r05bDelay.released === 0) {
              window.__r05bDelay.released++;
              resolve(c);
            }
          };
        }));
      };
      if (sc && sc._scheduleScrollPrewarm) sc._scheduleScrollPrewarm(0);
    }""")
    page.wait_for_timeout(60); cm.step_vclock(page, 500)
    page.wait_for_timeout(200)
    calls0 = page.evaluate("() => window.__r05bDelay.calls")
    if calls0 == 0:
        page.evaluate("() => { const sc=NeuralScene.current; if (sc._scrollSettling===true && sc._prewarmScrollNext) sc._prewarmScrollNext(); }")
        page.wait_for_timeout(250)
    r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
      return {x:rr.left+rr.width/2, y:rr.top+rr.height/2}; }""")
    page.mouse.move(r["x"], r["y"]); wheel_active(page, 700)
    delay_crop = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.width), Math.ceil(r.height)]; }""")
    delayed_active = coverage_snapshot(page, specs, delay_crop)
    wheel_active(page, -1000)
    delayed_reverse = coverage_snapshot(page, specs, delay_crop)
    page.evaluate("() => { location.hash = '#/modules'; }")
    page.wait_for_timeout(200); cm.step_vclock(page, 80)
    page.evaluate("() => { if (window.__r05bDelay.release) window.__r05bDelay.release(); }")
    page.wait_for_timeout(120); cm.step_vclock(page, 250)
    switch_state = page.evaluate("""() => {
      const sc = NeuralScene.current;
      let oldInCache = false, oldCount = 0;
      const olds = (window.__r05bDelay && window.__r05bDelay.oldCanvases) || [];
      if (sc && sc._scrollCache) sc._scrollCache.forEach(v => {
        if (v && v.__r05bOld) oldInCache = true;
        if (olds.indexOf(v) >= 0) oldCount++;
      });
      return {hash: location.hash, oldInCache, oldCount,
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
              overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
              effect:document.querySelector('.app-shell').hasAttribute('data-scroll-effect'),
              blocks: sc && sc._scrollBlocks ? sc._scrollBlocks.length : null,
              cacheSize: sc && sc._scrollCache ? sc._scrollCache.size : null,
              delay: window.__r05bDelay ? {calls:window.__r05bDelay.calls, released:window.__r05bDelay.released} : null};
    }""")
    cm.step_vclock(page, 900)
    switch_settled = page.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      effect:document.querySelector('.app-shell').hasAttribute('data-scroll-effect')})""")
    result["delayed_snapshot_reverse_switch"] = {
        "delayed_active": delayed_active, "delayed_reverse": delayed_reverse,
        "after_section_switch": switch_state, "new_route_settled": switch_settled,
        "ok": bool(delayed_active.get("masks", 0) > 0 and
                   delayed_active.get("overlay") == "visible" and
                   delayed_active.get("hits", 0) > 0 and
                   delayed_reverse.get("masks", 0) > 0 and
                   delayed_reverse.get("hits", 0) > 0 and
                   not switch_state.get("oldInCache") and
                   switch_state.get("masks") == 0 and
                   switch_state.get("overlay") == "hidden" and
                   switch_settled.get("masks") == 0 and
                   switch_settled.get("overlay") == "hidden"),
    }
    ctx.close()
    # Mobile touch swipe
    mctx = h.context(viewport={"width": 390, "height": 844}, touch=True)
    page, errs = h.boot(stand, mctx, "#/", wait_ms=1800, clock=True)
    cm.add_measure_style(page)
    cdp = mctx.new_cdp_session(page)
    try:
        cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
        r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
          return {x:rr.left+rr.width*0.5, y:rr.top+rr.height*0.72, top:rr.top, bottom:rr.bottom}; }""")
        x, y = r["x"], r["y"]
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart",
            "touchPoints": [{"x": x, "y": y, "id": 1, "radiusX": 4, "radiusY": 4, "force": 1}]})
        for step in (1, 2, 3, 4, 5):
            ny = y - step * 70
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove",
                "touchPoints": [{"x": x, "y": ny, "id": 1, "radiusX": 4, "radiusY": 4, "force": 1}]})
            page.wait_for_timeout(25)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_timeout(600)
        cm.step_vclock(page, 34)
        crop3 = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
          return [Math.floor(rr.left), Math.floor(rr.top), Math.ceil(rr.width), Math.ceil(rr.height)]; }""")
        swipe_cov = coverage_snapshot(page, cm.TARGET_SPECS["status"], crop3)
        cm.step_vclock(page, 900)
        swipe_settled = page.evaluate("""() => ({scrollTop:document.querySelector('main.scroll-area').scrollTop,
          masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
          overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})()})""")
        result["touch_swipe_mobile"] = {
            "coverage": swipe_cov, "settled": swipe_settled,
            "ok": bool(swipe_cov.get("scrollTop", 0) > 0 and swipe_cov.get("masks", 0) > 0 and
                       swipe_cov.get("overlay") == "visible" and
                       swipe_settled["masks"] == 0 and swipe_settled["overlay"] == "hidden"),
        }
    except Exception as e:
        result["touch_swipe_mobile"] = {"error": cm.sanitize(str(e), 300)}
    mctx.close()
    cm.write_json(out / "s3_cold_delay_switch.json", result)
    return result


def run_s4(h, stand, out):
    result = {"scenario": "S4_live_resize_zoom_data_font_wrap", "candidate_head": cm.git_rev(h.root),
              "at": cm.now_iso()}
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2400, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
      return {x:rr.left+rr.width/2, y:rr.top+rr.height/2}; }""")
    page.mouse.move(r["x"], r["y"])
    def step_active(cond_js, max_steps=5):
        for _ in range(max_steps):
            cm.step_vclock(page, 17)
            if page.evaluate(cond_js):
                return True
            page.wait_for_timeout(5)
        return False
    def wsnap(label):
        return page.evaluate("""() => { const sc=NeuralScene.current; const m=document.querySelector('main.scroll-area');
          const out=document.querySelector('.nc-scroll-overlay'); const prep=sc._fxPreparedFrame;
          return {rev:sc.layoutRevision, blocks:(sc._scrollBlocks||[]).length,
                  cards:document.querySelectorAll('.module-card').length,
                  scrollTop:m.scrollTop, prepTop:prep&&prep.top, prepRev:prep&&prep.layoutRevision,
                  prepW:prep&&prep.width, prepH:prep&&prep.height,
                  client:[m.clientWidth,m.clientHeight],
                  outW:out?Math.round(out.getBoundingClientRect().width):null,
                  outBuf:out?[out.width,out.height]:null,
                  overflowX:document.documentElement.scrollWidth>window.innerWidth+2,
                  masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
                  overlay:out?getComputedStyle(out).visibility:null}; }""")
    # 1) normal wheel on modules -> active
    wheel_active(page, 190)
    crop = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left),Math.floor(r.top),Math.ceil(r.width),Math.ceil(r.height)]; }""")
    base_state = wsnap("base")
    base_cov = coverage_snapshot(page, cm.TARGET_SPECS["modules"], crop)
    # 2) live filter rows change via real Vue input event
    page.evaluate("""() => {
      const inp=document.querySelector('.module-search');
      const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
      setter.call(inp, 'Случайность');
      inp.dispatchEvent(new Event('input', {bubbles:true}));
    }""")
    page.wait_for_timeout(120); cm.step_vclock(page, 320)
    filter_state = page.evaluate("""() => { const sc=NeuralScene.current;
      const vis=[...document.querySelectorAll('.module-card')].map(c=>c.getAttribute('data-mod'));
      const maskedDetached=[...document.querySelectorAll('[data-nc-scroll-mask]')].filter(e=>!e.isConnected).length;
      return {rev:sc.layoutRevision, cards:vis.length, mods:vis,
              blocks:(sc._scrollBlocks||[]).length,
              masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
              maskedDetached,
              overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})()}; }""")
    # effect after filter on the new row set via real wheel
    wheel_active(page, 90)
    filter_scrolled = wsnap("filter")
    filter_cov = coverage_snapshot(page, cm.TARGET_SPECS["modules"], crop)
    # restore filter, let settle cleanly
    page.evaluate("""() => {
      const inp=document.querySelector('.module-search');
      const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
      setter.call(inp, '');
      inp.dispatchEvent(new Event('input', {bubbles:true}));
    }""")
    page.wait_for_timeout(120); cm.step_vclock(page, 700)
    after_filter_restore = wsnap("restored")
    # 3) resize while effect active: wheel to activate, then resize
    page.mouse.move(r["x"], r["y"]); wheel_active(page, -110)
    pre_resize = wsnap("pre-resize")
    page.set_viewport_size({"width": 980, "height": 720})
    page.wait_for_timeout(180)
    step_active("""() => { const sc=NeuralScene.current; const prep=sc._fxPreparedFrame; const m=document.querySelector('main.scroll-area');
      return prep && prep.layoutRevision === sc.layoutRevision && prep.width === m.clientWidth &&
             document.querySelectorAll('[data-nc-scroll-mask]').length > 0 &&
             (()=>{const o=document.querySelector('.nc-scroll-overlay');return o && getComputedStyle(o).visibility==='visible'})(); }""", max_steps=5)
    resize_state = wsnap("resize")
    crop_r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left),Math.floor(r.top),Math.ceil(r.width),Math.ceil(r.height)]; }""")
    resize_cov = coverage_snapshot(page, cm.TARGET_SPECS["modules"], crop_r)
    cm.step_vclock(page, 900)
    resize_settled = wsnap("resize-settled")
    # 4) font-scale change, then real wheel -> new geometry confirmed
    pre_font = wsnap("pre-font")
    page.evaluate("() => document.documentElement.setAttribute('data-font-scale','1.2')")
    page.wait_for_timeout(180); cm.step_vclock(page, 500)
    font_after_change = wsnap("font-changed")
    page.mouse.move(500, 400); wheel_active(page, -100)
    font_state = wsnap("font-scroll")
    font_state["cardTitleH"] = page.evaluate("""() => [...document.querySelectorAll('.module-card .module-title')].slice(0,3).map(e=>Math.round(e.getBoundingClientRect().height*10)/10)""")
    font_cov = coverage_snapshot(page, cm.TARGET_SPECS["modules"], crop_r)
    result["modules_live"] = {
        "base": base_state, "base_coverage": base_cov,
        "filtered": filter_state, "filtered_scrolled": filter_scrolled,
        "filtered_coverage": filter_cov,
        "after_filter_restore": after_filter_restore,
        "pre_resize": pre_resize,
        "resize_immediate_after_wheel": resize_state,
        "resize_coverage": resize_cov, "resize_settled": resize_settled,
        "pre_font": pre_font, "font_after_change": font_after_change,
        "font_scale": font_state, "font_coverage": font_cov,
        "ok": bool(base_state["masks"] > 0 and base_state["overlay"] == "visible" and
                   base_state["prepTop"] == base_state["scrollTop"] and
                   base_state["prepRev"] == base_state["rev"] and
                   base_cov.get("masks", 0) > 0 and base_cov.get("overlay") == "visible" and
                   base_cov.get("hits", 0) > 0 and
                   filter_state["cards"] < base_state["cards"] and
                   filter_state["maskedDetached"] == 0 and
                   filter_scrolled["masks"] > 0 and filter_scrolled["overlay"] == "visible" and
                   filter_scrolled["prepTop"] == filter_scrolled["scrollTop"] and
                   filter_scrolled["prepRev"] == filter_scrolled["rev"] and
                   filter_cov.get("masks", 0) > 0 and filter_cov.get("hits", 0) > 0 and
                   after_filter_restore["masks"] == 0 and after_filter_restore["overlay"] == "hidden" and
                   resize_state["rev"] > pre_resize["rev"] and
                   resize_state["masks"] > 0 and resize_state["overlay"] == "visible" and
                   resize_state["prepTop"] == resize_state["scrollTop"] and
                   resize_state["prepRev"] == resize_state["rev"] and
                   resize_state["prepW"] == resize_state["client"][0] and
                   resize_state["prepH"] == resize_state["client"][1] and
                   not resize_state["overflowX"] and
                   resize_cov.get("masks", 0) > 0 and resize_cov.get("overlay") == "visible" and
                   resize_cov.get("hits", 0) > 0 and
                   resize_settled["masks"] == 0 and resize_settled["overlay"] == "hidden" and
                   font_state["rev"] > pre_font["rev"] and
                   font_state["masks"] > 0 and font_state["overlay"] == "visible" and
                   font_state["prepTop"] == font_state["scrollTop"] and
                   font_state["prepRev"] == font_state["rev"] and
                   font_cov.get("masks", 0) > 0 and font_cov.get("overlay") == "visible" and
                   font_cov.get("hits", 0) > 0),
        "errors": errs[:10],
    }
    ctx.close()
    # DPR 2 context
    ctx2 = h.context(viewport={"width": 1280, "height": 800}, dpr=2)
    page2, errs2 = h.boot(stand, ctx2, "#/modules", wait_ms=2200, wait_cache=True, clock=True)
    cm.add_measure_style(page2)
    page2.mouse.move(640, 400)
    prev2 = scroll_top_now(page2)
    page2.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=170; }")
    wait_until_scrolled(page2, prev2)
    page2.wait_for_timeout(10)
    step_until_scroll_active(page2)
    dpr_state = page2.evaluate("""() => { const sc=NeuralScene.current; const out=document.querySelector('.nc-scroll-overlay');
      const prep=sc._fxPreparedFrame;
      return {dpr:devicePixelRatio, prepDpr:prep&&prep.dpr,
              prepW:prep&&prep.width, outBufW:out?out.width:null, outCssW:out?out.clientWidth:null,
              masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
              overlay:out?getComputedStyle(out).visibility:null}; }""")
    crop2 = page2.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left),Math.floor(r.top),Math.ceil(r.width),Math.ceil(r.height)]; }""")
    # crop coordinates in CSS px; png decode at DPR2; coverage_snapshot assumes dpr1 -> skip; record geometry only
    dpr_ok = (dpr_state["dpr"] == 2 and dpr_state["prepDpr"] == 2 and
              dpr_state["outBufW"] is not None and
              abs(dpr_state["outBufW"] - (dpr_state["prepW"] or 0) * 2) <= 3 and
              dpr_state["masks"] > 0)
    result["dpr2"] = {"state": dpr_state, "ok": bool(dpr_ok), "errors": errs2[:10]}
    ctx2.close()
    # Scope change data refresh on Status (real interaction)
    ctx3 = h.context()
    page3, errs3 = h.boot(stand, ctx3, "#/", wait_ms=2300, clock=False)
    cm.add_measure_style(page3)
    page3.click(".scope-trigger"); page3.wait_for_timeout(600)
    clicked = False
    try:
        page3.click('#scope-panel .scope-option[data-scope-key="-1001987654321"]', timeout=3000)
        clicked = True
    except Exception as e:
        scope_err = cm.sanitize(str(e), 200)
    page3.wait_for_timeout(1200)
    scope_state = page3.evaluate("""() => {
      const trig=document.querySelector('.scope-trigger');
      const sc=NeuralScene.current;
      return {hash:location.hash, trigger:(trig?trig.innerText:'').replace(/\\s+/g,' ').trim(),
              badge:(document.querySelector('.scope-trigger .badge')||{}).innerText||'',
              masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
              overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
              effect:document.querySelector('.app-shell').hasAttribute('data-scroll-effect'),
              rev:sc.layoutRevision,
              summary:(document.querySelector('.nc-home-summary')||{}).innerText?document.querySelector('.nc-home-summary').innerText.slice(0,160):''};
    }""")
    # scroll after scope switch and check coverage (freeze clock after switch for stable pair)
    cm.install_vclock(page3); cm.step_vclock(page3, 60)
    page3.mouse.move(600, 400); page3.mouse.wheel(0, 200); page3.wait_for_timeout(40)
    for _ in range(6):
        cm.step_vclock(page3, 17)
        if page3.evaluate("""() => { const o=document.querySelector('.nc-scroll-overlay');
          return document.querySelectorAll('[data-nc-scroll-mask]').length > 0 && o && getComputedStyle(o).visibility === 'visible'; }"""):
            break
        page3.wait_for_timeout(5)
    crop3 = page3.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left),Math.floor(r.top),Math.ceil(r.width),Math.ceil(r.height)]; }""")
    scope_cov = coverage_snapshot(page3, cm.TARGET_SPECS["status"], crop3)
    cm.step_vclock(page3, 900)
    scope_settled = page3.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})()})""")
    result["scope_change_status"] = {"clicked": clicked, "trigger_contains_test": "Тестовая" in scope_state["trigger"],
        "state": scope_state, "coverage": scope_cov, "settled": scope_settled,
        "ok": bool(clicked and "Тестовая" in scope_state["trigger"] and
                   scope_state["masks"] == 0 and scope_state["overlay"] == "hidden" and
                   scope_cov.get("masks", 0) > 0 and scope_cov.get("overlay") == "visible" and
                   scope_cov.get("hits", 0) > 0 and scope_settled["masks"] == 0 and
                   scope_settled["overlay"] == "hidden"),
        "errors": errs3[:10]}
    ctx3.close()
    cm.write_json(out / "s4_live_update.json", result)
    return result


def source_hash(page):
    return page.evaluate("""() => {
      const sc = NeuralScene.current;
      const src = sc && sc.vendor && sc.vendor.scrollSource;
      if (!src) return null;
      const c = document.createElement('canvas'); c.width = Math.min(240, src.width); c.height = Math.min(160, src.height);
      const cx = c.getContext('2d'); cx.drawImage(src, 0, 0, c.width, c.height);
      const d = cx.getImageData(0,0,c.width,c.height).data;
      let h = 2166136261 >>> 0, nz = 0;
      for (let i=0;i<d.length;i++) { h ^= d[i]; h = Math.imul(h, 16777619) >>> 0; if ((i & 3) === 3 && d[i] > 8) nz++; }
      return {hash: h, w: src.width, h: src.height, nz};
    }""")


def run_s5(h, stand, out):
    result = {"scenario": "S5_errors_privacy_focus_selection_reduced", "candidate_head": cm.git_rev(h.root),
              "at": cm.now_iso()}
    # Main modules page, deterministic clock for secret/focus/selection/context loss
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2400, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    # Privacy: secret typed into a focused test input inside a real active card
    # must not enter effect source rasters / DOM copies; input stays native.
    ctx_priv = h.context()
    ppriv, perrs = h.boot(stand, ctx_priv, "#/", wait_ms=2200, wait_cache=True, clock=True)
    cm.add_measure_style(ppriv)
    ppriv.evaluate("""() => {
      const card=document.querySelector('.status-health') || document.querySelector('.status-grid > .card');
      const inp=document.createElement('input');
      inp.type='text'; inp.id='r05b-secret-input'; inp.className='field'; inp.placeholder='review private input';
      inp.style.cssText='display:block;width:220px;height:32px;margin:6px 0;';
      card.insertBefore(inp, card.firstChild);
      const m=document.querySelector('main.scroll-area');
      const mr=m.getBoundingClientRect(), ir=inp.getBoundingClientRect();
      m.scrollTop=Math.max(0, ir.top-mr.top+m.scrollTop-520);
    }""")
    ppriv.wait_for_timeout(30)
    # Confirm an active mask frame before measuring privacy (the compact
    # candidate settles quickly; fixed large clock steps can sample after the
    # active phase without masks, which is not the privacy state under test).
    if not step_until_scroll_active(ppriv):
        wheel_active(ppriv, 20)
    inp_rect = ppriv.evaluate("""() => { const e=document.querySelector('#r05b-secret-input'); const r=e.getBoundingClientRect();
      const main=document.querySelector('main.scroll-area').getBoundingClientRect();
      return {r:[r.left,r.top,r.width,r.height], main:[main.left,main.top,main.width,main.height],
              visible:r.width>10&&r.height>10, scrollTop:document.querySelector('main.scroll-area').scrollTop}; }""")
    def source_alpha_rect(page, rect):
        return page.evaluate("""(rect) => {
          const sc=NeuralScene.current; const out=document.querySelector('.nc-scroll-overlay');
          const src=sc.vendor.scrollSource; if(!src||!out) return null;
          const or=out.getBoundingClientRect();
          const sx=src.width/Math.max(1,or.width), sy=src.height/Math.max(1,or.height);
          const x0=Math.max(0,Math.floor((rect[0]-or.left)*sx));
          const y0=Math.max(0,Math.floor((rect[1]-or.top)*sy));
          const x1=Math.min(src.width,Math.ceil((rect[0]+rect[2]-or.left)*sx));
          const y1=Math.min(src.height,Math.ceil((rect[1]+rect[3]-or.top)*sy));
          if(x1<=x0||y1<=y0) return {alpha:0,n:0};
          const d=src.getContext('2d').getImageData(x0,y0,x1-x0,y1-y0).data;
          let nz=0; for(let i=3;i<d.length;i+=4) if(d[i]>8) nz++;
          return {alpha:nz,n:(x1-x0)*(y1-y0)};
        }""", rect)
    before_diag = ppriv.evaluate(DIAG)
    h0 = source_hash(ppriv)
    alpha_before = source_alpha_rect(ppriv, inp_rect["r"])
    secret = "R05B_SECRET_DO_NOT_LEAK_7f3a"
    ppriv.click("#r05b-secret-input")
    ppriv.keyboard.type(secret)
    ppriv.wait_for_timeout(40)
    secret_state = ppriv.evaluate("""(secret) => {
      const inp=document.querySelector('#r05b-secret-input');
      const active=document.activeElement===inp;
      let inDomText=0, inAttrs=0;
      const bodyText=document.body.innerText||'';
      if (bodyText.includes(secret)) inDomText++;
      document.querySelectorAll('*').forEach(e=>{
        for (const a of e.attributes) if ((a.value||'').includes(secret)) inAttrs++;
      });
      const maskedAncestor=!!(inp.closest('[data-nc-scroll-mask],[data-nc-scroll-mask-text]'));
      const cs=getComputedStyle(inp);
      return {value:inp.value, active, inDomText, inAttrs, maskedAncestor,
              fill:cs.webkitTextFillColor, color:cs.color,
              visible:inp.getBoundingClientRect().width>10};
    }""", secret)
    h1 = source_hash(ppriv)
    alpha_with_secret = source_alpha_rect(ppriv, inp_rect["r"])
    ppriv.evaluate("""() => { const i=document.querySelector('#r05b-secret-input');
      i.value=''; i.dispatchEvent(new Event('input', {bubbles:true})); }""")
    ppriv.wait_for_timeout(30)
    h2 = source_hash(ppriv)
    after_clear_diag = ppriv.evaluate(DIAG)
    result["privacy_focus_input"] = {
        "input_rect": inp_rect,
        "overlay_before": before_diag["overlay"]["visibility"] if before_diag["overlay"] else None,
        "masks_before": before_diag["masksCount"],
        "alpha_before": alpha_before,
        "secret_in_input": secret_state["value"] == secret,
        "input_focused": secret_state["active"],
        "input_native_visible": secret_state["visible"],
        "input_masked_ancestor_attr_present": secret_state["maskedAncestor"],
        "input_computed_fill": secret_state["fill"],
        "input_computed_color": secret_state["color"],
        "source_alpha_in_input_rect": alpha_with_secret,
        "overlay_after_clear": after_clear_diag["overlay"]["visibility"] if after_clear_diag["overlay"] else None,
        "masks_after_clear": after_clear_diag["masksCount"],
        "secret_in_dom_text": secret_state["inDomText"],
        "secret_in_attrs": secret_state["inAttrs"],
        "source_hash_before": h0, "source_hash_with_secret": h1, "source_hash_after_clear": h2,
        "source_unchanged_by_secret": bool(h0 and h1 and h0["hash"] == h1["hash"]),
        "source_cleared_without_secret": bool(h1 and h1.get("nz", 1) == 0),
        "ok": bool(secret_state["value"] == secret and secret_state["active"] and
                   secret_state["visible"] and
                   secret_state["fill"] not in ("rgba(0, 0, 0, 0)", "transparent") and
                   secret_state["inDomText"] == 0 and secret_state["inAttrs"] == 0 and
                   alpha_with_secret and alpha_with_secret["alpha"] == 0 and
                   before_diag["overlay"] and before_diag["overlay"]["visibility"] == "visible" and
                   before_diag["masksCount"] > 0 and
                   h0 and h1 and (h0["hash"] == h1["hash"] or h1.get("nz", 1) == 0)),
        "errors": perrs[:5],
    }
    ctx_priv.close()
    # focus/typing/click preserved on Modules search input
    page.click(".module-search"); page.keyboard.type("Случайность")
    page.wait_for_timeout(80); cm.step_vclock(page, 120)
    click_filter = page.evaluate("""() => {
      const inp=document.querySelector('.module-search');
      const focused=document.activeElement===inp;
      const val=inp.value;
      const btn=document.querySelector('.module-filter-btn');
      if (btn) btn.click();
      return {focused, val, btn:!!btn};
    }""")
    page.wait_for_timeout(80); cm.step_vclock(page, 120)
    result["focus_typing_click"] = {"state": click_filter,
        "ok": bool(click_filter["focused"] and click_filter["val"] == "Случайность" and click_filter["btn"])}
    page.fill(".module-search", ""); page.wait_for_timeout(80); cm.step_vclock(page, 220)
    page.evaluate("() => { const b=document.querySelector('.module-filter-btn'); if(b&&!b.classList.contains('active')) b.click(); }")
    page.wait_for_timeout(80); cm.step_vclock(page, 220)
    # Selector popup while scroll effect active
    page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=220; }")
    page.wait_for_timeout(15); cm.step_vclock(page, 120)
    before_open = page.evaluate(DIAG)
    page.click(".scope-trigger")
    page.wait_for_timeout(500)
    popup = page.evaluate("""() => {
      const p=document.querySelector('#scope-panel');
      if (!p) return {open:false};
      const pr=p.getBoundingClientRect();
      const rows=[...p.querySelectorAll('.scope-option')].map(e=>{const r=e.getBoundingClientRect();
        return {key:e.getAttribute('data-scope-key'), r:[r.left,r.top,r.width,r.height]};});
      const row=rows[0];
      const topEl=row?document.elementFromPoint(row.r[0]+row.r[2]/2, row.r[1]+row.r[3]/2):null;
      const eff=document.querySelector('.nc-scope-select-effect');
      return {open:true, panel:[pr.left,pr.top,pr.width,pr.height], rows:rows.length,
              topmostInPanelOrEffect: !!(topEl && (topEl.closest('#scope-panel')||topEl.closest('.nc-scope-select-effect')||topEl.closest('.cui-ps'))),
              topmostTag: topEl ? topEl.tagName : null,
              effectRoot: !!eff, effectCanvas: !!(eff && eff.querySelector('canvas')),
              scrollOverlay: (()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})()};
    }""")
    # type search query in scope search input
    search_ok = page.evaluate("""() => {
      const inp=document.querySelector('#scope-panel input[type="search"]');
      if (!inp) return {found:false};
      inp.focus();
      const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
      setter.call(inp, 'Тест'); inp.dispatchEvent(new Event('input',{bubbles:true}));
      return {found:true};
    }""")
    page.wait_for_timeout(350)
    search_state = page.evaluate("""() => {
      const inp=document.querySelector('#scope-panel input[type="search"]');
      const rows=[...document.querySelectorAll('#scope-panel .scope-option')].map(e=>(e.innerText||'').replace(/\\s+/g,' ').trim());
      const eff=document.querySelector('.nc-scope-select-effect');
      return {value: inp?inp.value:null, focused: document.activeElement===inp,
              rows, rowCount: rows.length,
              effectCanvas: eff ? !!eff.querySelector('canvas') : false};
    }""")
    # unique no-match query must not be copied into effect DOM/canvas text
    page.fill('#scope-panel input[type="search"]', 'zzz-no-such-chat')
    page.wait_for_timeout(350)
    search_nomatch = page.evaluate("""() => {
      const inp=document.querySelector('#scope-panel input[type="search"]');
      const rows=[...document.querySelectorAll('#scope-panel .scope-option')].map(e=>(e.innerText||'').replace(/\\s+/g,' ').trim());
      const eff=document.querySelector('.nc-scope-select-effect');
      return {value: inp?inp.value:null, focused: document.activeElement===inp,
              rows, rowCount: rows.length,
              effectTextHasQuery: eff ? (eff.innerText||'').includes('zzz-no-such-chat') : null,
              effectCanvas: eff ? !!eff.querySelector('canvas') : false};
    }""")
    page.keyboard.press("Escape"); page.wait_for_timeout(350)
    after_close = page.evaluate("""() => ({panel:!!document.querySelector('#scope-panel'),
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      masks:document.querySelectorAll('[data-nc-scroll-mask]').length})""")
    result["selector_while_active"] = {
        "before": {"masks": before_open["masksCount"],
                   "overlay": before_open["overlay"]["visibility"] if before_open["overlay"] else None},
        "popup": popup, "search": search_state, "search_nomatch": search_nomatch,
        "after_close": after_close,
        "ok": bool(popup.get("open") and popup.get("topmostInPanelOrEffect") and
                   popup.get("effectRoot") and search_state.get("focused") and
                   search_state.get("value") == "Тест" and
                   search_state.get("rowCount") == 2 and
                   "Тестовая" in " ".join(search_state.get("rows", [])) and
                   search_nomatch.get("focused") and
                   not search_nomatch.get("effectTextHasQuery") and
                   not after_close["panel"]),
    }
    # Text selection while effect active (real mouse drag on visible card title)
    page.evaluate("""() => {
      const m=document.querySelector('main.scroll-area');
      const el=document.querySelector(".module-group-title");
      if (el) { const mr=m.getBoundingClientRect(), r=el.getBoundingClientRect();
        const docTop=r.top-mr.top+m.scrollTop; m.scrollTop=Math.max(0, docTop-70); }
    }""")
    page.wait_for_timeout(20); cm.step_vclock(page, 120)
    sel_click_err = None
    try:
        r = page.evaluate("""() => { const e=document.querySelector(".module-group-title");
          const r=e.getBoundingClientRect(); return [r.left,r.top,r.width,r.height]; }""")
        sx = r[0] + 4; sy = r[1] + r[3]/2; ex = r[0] + r[2] - 4
        page.mouse.move(sx, sy); page.mouse.down(); page.mouse.move(ex, sy, steps=5); page.mouse.up()
    except Exception as e:
        sel_click_err = cm.sanitize(str(e), 200)
    page.wait_for_timeout(180); cm.step_vclock(page, 60)
    selection = page.evaluate("""() => {
      const sel=window.getSelection();
      const el=document.querySelector(".module-group-title");
      const cs=el?getComputedStyle(el):null;
      let maskedAnc=null;
      if (el) { let p=el; while(p&&p!==document.body){ if(p.hasAttribute&&p.hasAttribute('data-nc-scroll-mask-text')) {maskedAnc=p;} p=p.parentElement; } }
      return {text: sel?sel.toString():'', collapsed: sel?sel.isCollapsed:null,
              fill: cs?cs.webkitTextFillColor:null, color: cs?cs.color:null,
              maskedAncestor: !!maskedAnc,
              overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
              masks:document.querySelectorAll('[data-nc-scroll-mask]').length};
    }""")
    result["selection_active"] = {"state": selection,
        "ok": bool(selection["text"] and not selection["collapsed"] and
                   (selection["fill"] == selection["color"] or not selection["maskedAncestor"])),
        "click_error": sel_click_err}
    page.evaluate("() => { const s=window.getSelection(); if(s) s.removeAllRanges(); }")
    ctx.close()
    # Snapshot reject: fresh page, fast path still works and settles clean
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2300, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    page.evaluate("""() => {
      const sc=NeuralScene.current;
      window.__r05bReject = {calls:0};
      const orig=window.NeuralVendor.snapshot;
      window.__r05bOrigSnapshot = orig;
      window.NeuralVendor.snapshot=function(){ window.__r05bReject.calls++; return Promise.reject(new Error('review reject')); };
    }""")
    page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=330; }")
    try:
        page.wait_for_function("""() => { const o=document.querySelector('.nc-scroll-overlay');
          return document.querySelector('main.scroll-area').scrollTop>0 && o && getComputedStyle(o).visibility==='visible'; }""",
          timeout=2000)
    except Exception:
        pass
    cm.step_vclock(page, 40)
    crop = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect();
      return [Math.floor(r.left),Math.floor(r.top),Math.ceil(r.width),Math.ceil(r.height)]; }""")
    reject_cov = coverage_snapshot(page, cm.TARGET_SPECS["modules"], crop)
    page.evaluate("() => { const sc=NeuralScene.current; if(sc._scheduleScrollPrewarm) sc._scheduleScrollPrewarm(0); }")
    page.wait_for_timeout(40); cm.step_vclock(page, 500)
    reject_state = page.evaluate("""() => ({calls: window.__r05bReject ? window.__r05bReject.calls : 0,
      masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      effect:document.querySelector('.app-shell').hasAttribute('data-scroll-effect')})""")
    result["snapshot_reject"] = {"coverage": reject_cov, "state": reject_state,
        "ok": bool(reject_cov.get("hits", 0) > 0 and reject_cov.get("masks", 0) > 0 and
                   reject_cov.get("overlay") == "visible" and
                   reject_state["masks"] == 0 and reject_state["overlay"] == "hidden")}
    ctx.close()
    # Context loss with active effect and focused control / click survival (fresh page)
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2300, wait_cache=True, clock=True)
    cm.add_measure_style(page)
    page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=220; }")
    page.wait_for_timeout(50); cm.step_vclock(page, 120)
    page.click(".module-search"); page.keyboard.type("x")
    before_loss = page.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      focused: document.activeElement===document.querySelector('.module-search'),
      value: document.querySelector('.module-search').value})""")
    loss = page.evaluate("""() => {
      const out=document.querySelector('.nc-scroll-overlay');
      if(!out) return {error:'no overlay'};
      let gl=null, ext=null;
      for (const t of ['webgl2','webgl']) { try { const c=out.getContext(t); if(c){gl=c;break;} } catch(e){} }
      if (!gl) return {error:'no webgl context'};
      try { ext=gl.getExtension('WEBGL_lose_context'); } catch(e) {}
      if (!ext) return {error:'no lose extension'};
      ext.loseContext();
      window.__r05bLoseExt = ext;
      return {lost:true};
    }""")
    page.wait_for_timeout(300)
    after_loss = page.evaluate("""() => ({masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
      overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
      lostFlag: !!(window.NeuralScene&&NeuralScene.current&&NeuralScene.current._scrollContextLost),
      focused: document.activeElement===document.querySelector('.module-search'),
      value: document.querySelector('.module-search').value,
      clickable: (()=>{ const b=document.querySelector('.module-filter-btn'); if(!b) return false;
        b.click(); return b.classList.contains('active'); })()})""")
    restored = {"attempted": False, "restored": False, "note": ""}
    try:
        page.evaluate("""() => { if (window.__r05bLoseExt) { window.__r05bLoseExt.restoreContext(); return true; } return false; }""")
        restored["attempted"] = True
        page.wait_for_timeout(700)
        rs = page.evaluate("""() => ({lostFlag: !!(window.NeuralScene&&NeuralScene.current&&NeuralScene.current._scrollContextLost),
          overlay:(()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
          engine: !!(window.NeuralScene&&NeuralScene.current&&NeuralScene.current.vendor&&NeuralScene.current.vendor.scrollEngine)})""")
        restored.update(rs)
        restored["restored"] = bool(rs["lostFlag"] is False and rs["engine"])
    except Exception as e:
        restored["error"] = cm.sanitize(str(e), 200)
    result["context_loss"] = {"before": before_loss, "loss": loss, "after": after_loss,
        "restore": restored,
        "ok": bool(loss.get("lost") and after_loss["masks"] == 0 and
                   after_loss["overlay"] in ("hidden", "visible") and
                   after_loss["focused"] and after_loss["value"] == "x" and
                   after_loss["clickable"]),
        "note": "Loss must clear masks/hide overlay and keep DOM controls usable; "
                "restore path recorded separately (SwiftShader may not fire restore)."}
    ctx.close()
    # Reduced motion context
    rctx = h.context()
    rctx.close()
    rctx = h.browser.new_context(viewport=cm.DEFAULT_VIEWPORT, device_scale_factor=1,
                                 reduced_motion="reduce", color_scheme="dark", locale="ru-RU")
    rpage, rerrs = h.boot(stand, rctx, "#/modules", wait_ms=1800, clock=False)
    cm.add_measure_style(rpage)
    rpage.mouse.move(600, 400); rpage.mouse.wheel(0, 400); rpage.wait_for_timeout(300)
    rm = rpage.evaluate("""() => {
      const sc=NeuralScene.current;
      const out=document.querySelector('.nc-scroll-overlay');
      const inp=document.querySelector('.module-search');
      return {reduced: sc && sc.reduced,
        masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
        overlay: out?getComputedStyle(out).display+'/'+getComputedStyle(out).visibility:null,
        hasOverlay: !!out,
        cards:document.querySelectorAll('.module-card').length,
        readable:(document.querySelector('.module-card .module-title')||{}).innerText||'',
        inputVisible: !!(inp && inp.getBoundingClientRect().width>10),
        engine: !!(sc&&sc.vendor&&sc.vendor.scrollEngine)};
    }""")
    # interaction in reduced motion
    rpage.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=0; }")
    rpage.click(".scope-trigger"); rpage.wait_for_timeout(400)
    rm_interact = rpage.evaluate("""() => ({scopePanel:!!document.querySelector('#scope-panel'),
      rows:document.querySelectorAll('#scope-panel .scope-option').length})""")
    rpage.keyboard.press("Escape")
    result["reduced_motion"] = {"state": rm, "scope_interaction": rm_interact,
        "ok": bool(rm["reduced"] and rm["masks"] == 0 and
                   (not rm["hasOverlay"] or "hidden" in (rm["overlay"] or "") or "none" in (rm["overlay"] or "")) and
                   rm["cards"] > 0 and rm["readable"] and rm_interact["scopePanel"] and rm_interact["rows"] > 0),
        "errors": rerrs[:10]}
    rctx.close()
    cm.write_json(out / "s5_errors_privacy.json", result)
    return result


def make_scene_mutant(root, kind):
    src = (pathlib.Path(root) / "web/static/neural/neural-scene.js").read_text(encoding="utf-8")
    if kind == "no_graphics":
        old = "      var entry = sceneSelf._fxKeyEntry(el, role);\n      if (recordsByKey.has(entry.key)) return recordsByKey.get(entry.key);"
        new = ("      var entry = sceneSelf._fxKeyEntry(el, role);\n"
               "      if (role !== 'text') return null; // reviewer S6 mutation: graphics layers disabled\n"
               "      if (recordsByKey.has(entry.key)) return recordsByKey.get(entry.key);")
        if old not in src:
            return None, "no_graphics anchor not found"
        return src.replace(old, new, 1), "patched ensureRecord: role !== 'text' returns null"
    if kind == "stale_frame":
        old = "    var existing = this._fxPreparedFrame;\n    if (!force && existing && existing.valid &&"
        new = ("    var existing = this._fxPreparedFrame;\n"
               "    if (existing && existing.valid && existing.host) return existing; // reviewer S6 mutation: stale frame\n"
               "    if (!force && existing && existing.valid &&")
        if old not in src:
            return None, "stale_frame existing anchor not found"
        out = src.replace(old, new, 1)
        old_same = "  function sameScrollFrame(prepared, scene) {\n    var host = scene.vendor.scrollHost;"
        new_same = "  function sameScrollFrame(prepared, scene) {\n    return true; // reviewer S6 mutation: accept stale frame\n    var host = scene.vendor.scrollHost;"
        if old_same not in out:
            return None, "stale_frame sameScrollFrame anchor not found"
        return out.replace(old_same, new_same, 1), "patched _updateScrollSource & sameScrollFrame"
    return None, "unknown mutation"


def run_s6(h, stand, out):
    result = {"scenario": "S6_reviewer_mutation_checks", "candidate_head": cm.git_rev(h.root),
              "at": cm.now_iso(), "mutants": {}}
    ng, desc = make_scene_mutant(h.root, "no_graphics")
    if ng is None:
        result["mutants"]["no_graphics"] = {"error": desc, "failed_as_expected": False}
    else:
        r = run_s2(h, stand, out, mutation_scene_body=ng, label="mutant_no_graphics")
        result["mutants"]["no_graphics"] = {
            "patch": desc, "s2_passed": r["passed"],
            "graphics_fail_count": len(r["graphics_fail"]),
            "graphics_fail": r["graphics_fail"],
            "failed_as_expected": bool(not r["passed"])}
    sf, desc2 = make_scene_mutant(h.root, "stale_frame")
    if sf is None:
        result["mutants"]["stale_frame"] = {"error": desc2, "failed_as_expected": False}
    else:
        r = run_s1(h, stand, out, mutation_scene_body=sf, label="mutant_stale_frame")
        result["mutants"]["stale_frame"] = {
            "patch": desc2, "s1_ok": r["ok"],
            "failed_targets": len(r.get("failed_targets", [])),
            "geometry_mismatch_frames": len(r.get("geometry_mismatch", [])),
            "stale_mask_frames": r.get("stale_mask_frames"),
            "failed_as_expected": not r["ok"]}
    result["ok"] = bool(result["mutants"].get("no_graphics", {}).get("failed_as_expected") and
                        result["mutants"].get("stale_frame", {}).get("failed_as_expected"))
    cm.write_json(out / "s6_mutations.json", result)
    return result


def run_candidate_performance(h, stand, out):
    from capture_motion import PERF_INIT, pct
    result = {"candidate_head": cm.git_rev(h.root), "at": cm.now_iso(),
              "environment": "headless Chromium/SwiftShader, 1366x768 DPR1; not Android",
              "startup": {"cold": [], "warm": []}}
    for i in range(3):
        ctx = h.context(init_script=PERF_INIT)
        page = ctx.new_page()
        t0 = time.perf_counter()
        page.goto(stand.url("#/"), wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
        t_ready = time.perf_counter()
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current;
              return sc && sc.vendor && sc.vendor.scrollEngine && sc._scrollCache && sc._scrollCache.size >= 1; }""",
              timeout=15000)
            t_int = time.perf_counter()
        except Exception:
            t_int = None
        usage = page.evaluate("""() => {
          const nav = performance.getEntriesByType('navigation')[0] || {};
          const paints = {};
          for (const p of performance.getEntriesByType('paint')) paints[p.name] = Math.round(p.startTime);
          const res = {};
          for (const r of performance.getEntriesByType('resource')) {
            if (/(app\\.js|neural-scene|canvas-ui|html2canvas|app\\.css|neural\\.css)/.test(r.name))
              res[r.name.split('/').pop().split('?')[0]] = Math.round(r.duration);
          }
          return {nav:{domContentLoaded:Math.round(nav.domContentLoadedEventEnd||0),
                        load:Math.round(nav.loadEventEnd||0)},
                  paints, resources:res, now:Math.round(performance.now()),
                  hasVendor:!!(window.NeuralVendor&&NeuralVendor.hasCanvasUI&&NeuralVendor.hasCanvasUI()),
                  hasCapture:!!(window.NeuralVendor&&NeuralVendor.hasCapture&&NeuralVendor.hasCapture())};
        }""")
        result["startup"]["cold"].append({
            "wall_app_ready_ms": round((t_ready - t0) * 1000, 1),
            "wall_engine_cache_ms": round((t_int - t0) * 1000, 1) if t_int else None,
            "dom": usage, "perf": page.evaluate("() => window.__r05bPerf || null")})
        ctx.close()
    ctx = h.context(init_script=PERF_INIT)
    page = ctx.new_page()
    page.goto(stand.url("#/"), wait_until="domcontentloaded")
    page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(1200)
    for i in range(3):
        t0 = time.perf_counter()
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
        t_ready = time.perf_counter()
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current;
              return sc && sc.vendor && sc.vendor.scrollEngine && sc._scrollCache && sc._scrollCache.size >= 1; }""",
              timeout=15000)
            t_int = time.perf_counter()
        except Exception:
            t_int = None
        result["startup"]["warm"].append({
            "wall_app_ready_ms": round((t_ready - t0) * 1000, 1),
            "wall_engine_cache_ms": round((t_int - t0) * 1000, 1) if t_int else None,
            "perf": page.evaluate("() => window.__r05bPerf || null")})
    page.wait_for_timeout(1700)
    cm.add_measure_style(page)
    page.evaluate("""() => {
      const p = window.__r05bPerf;
      p.raf = []; p.long = []; p.tracking = true; p.lastRaf = 0;
      p.scrollLatency = [];
      const m = document.querySelector('main.scroll-area');
      if (m) {
        m.addEventListener('wheel', () => { p.wheelAt = performance.now(); }, {capture:true, passive:true});
        m.addEventListener('scroll', () => {
          if (p.wheelAt != null) { const s=p.wheelAt; p.wheelAt=null;
            requestAnimationFrame(() => p.scrollLatency.push(performance.now()-s)); }
        }, {passive:true});
      }
      window.__r05bHeapBefore = performance.memory ? performance.memory.usedJSHeapSize : null;
      const sc = NeuralScene.current;
      if (sc) sc._fxMetrics = {hits:0, misses:0, exact:0, fast:0};
    }""")
    r = page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const rr=m.getBoundingClientRect();
      return {x:rr.left+rr.width/2, y:rr.top+rr.height*0.55}; }""")
    page.mouse.move(r["x"], r["y"])
    for k in range(10):
        page.mouse.wheel(0, 110); page.wait_for_timeout(90)
    page.wait_for_timeout(450)
    perf = page.evaluate("""() => {
      const p=window.__r05bPerf, sc=NeuralScene.current;
      p.tracking=false;
      let cacheShapes={}, cacheCount=0;
      if (sc && sc._scrollCache) sc._scrollCache.forEach(v=>{ cacheCount++;
        const k=v&&v.__ncContentShape||'?'; cacheShapes[k]=(cacheShapes[k]||0)+1; });
      const m=document.querySelector('main.scroll-area');
      return {raf:p.raf.slice(), long:p.long.slice(), scrollLatency:p.scrollLatency.slice(),
        contexts:p.contexts, contextCalls:p.contextCalls,
        fxMetrics: sc ? sc._fxMetrics : null,
        scrollBlocks: sc && sc._scrollBlocks ? sc._scrollBlocks.length : null,
        cacheSize: cacheCount, cacheShapes,
        masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
        overlay: (()=>{const o=document.querySelector('.nc-scroll-overlay');return o?getComputedStyle(o).visibility:null})(),
        scrollTop: m?m.scrollTop:null,
        heapBefore: window.__r05bHeapBefore,
        heapAfter: performance.memory ? performance.memory.usedJSHeapSize : null,
        domNodes: document.querySelectorAll('*').length,
        canvases: document.querySelectorAll('canvas').length,
        portals: document.querySelectorAll('.nc-scope-select-effect,.nc-native-select-root,.cui-ps,[data-fx-portal]').length,
        scene: sc ? {threadOk:sc.threadOk, glLost:sc.glLost, mode:sc._mode?sc._mode():null,
                     vhs:!!(sc.vendor&&sc.vendor.vhs)} : null}; }""")
    raf = perf.pop("raf"); long = perf.pop("long"); lat = perf.pop("scrollLatency")
    raf_pos = [x for x in raf if x > 0.5]
    perf.update({
        "raf_interval_ms": {"all_callbacks": len(raf), "frame_interval_count": len(raf_pos),
                            "p50": pct(raf_pos, .5), "p95": pct(raf_pos, .95),
                            "p99": pct(raf_pos, .99),
                            "max": round(max(raf_pos), 3) if raf_pos else None,
                            "raw_ms": [round(float(x), 3) for x in raf_pos]},
        "long_tasks_ms": {"count": len(long), "total": round(sum(long), 1) if long else 0,
                          "max": round(max(long), 1) if long else None,
                          "raw_ms": [round(float(x), 1) for x in long]},
        "input_latency_ms": {"count": len(lat), "p50": pct(lat, .5),
                             "p95": pct(lat, .95),
                             "max": round(max(lat), 3) if lat else None,
                             "raw_ms": [round(float(x), 3) for x in lat]},
    })
    result["scroll_run"] = {"route": "#/", "wheel_events": 10, "perf": perf}
    result["startup"]["summary"] = {
        "cold_app_ready_ms_median": round(float(np.median(
            [x["wall_app_ready_ms"] for x in result["startup"]["cold"]])), 1),
        "warm_app_ready_ms_median": round(float(np.median(
            [x["wall_app_ready_ms"] for x in result["startup"]["warm"]])), 1),
    }
    ctx.close()
    cm.write_json(out / "performance_candidate.json", result)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", default=CANDIDATE_DEFAULT)
    ap.add_argument("--out", required=True)
    ap.add_argument("--section", default="all",
                    choices=["all", "scroll", "s1", "s2", "s3", "s4", "s5", "s6", "performance", "qrng", "select"])
    args = ap.parse_args()
    candidate = pathlib.Path(args.candidate).resolve()
    out = pathlib.Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    summary = {"candidate": str(candidate), "candidate_head": cm.git_rev(candidate),
               "section": args.section, "started": cm.now_iso(), "results": {}}
    with cm.Stand(candidate) as stand, cm.Harness(candidate, out) as h:
        sec = args.section
        def want(name): return sec in ("all", name)
        if want("scroll"):
            for rk in ("status", "modules", "ai_llm"):
                r = run_candidate_scroll(h, stand, out, rk)
                summary["results"]["scroll_" + rk] = {
                    "ok": r["roi_gate_all_ok"], "failed": [k for k, v in r["coverage_all"].items() if not v.get("ok")],
                    "insufficient": r["insufficient"],
                    "stale_mask_frames": r["diagnostics"]["stale_mask_frames"]}
        if want("s1"):
            r = run_s1(h, stand, out)
            summary["results"]["s1"] = {"ok": r["ok"], "failed": r["failed_targets"],
                "geometry_mismatch": len(r["geometry_mismatch"]),
                "stale_masks": r["stale_mask_frames"], "foreign_ok": r["foreign_ok"]}
        if want("s2"):
            r = run_s2(h, stand, out)
            summary["results"]["s2"] = {"ok": r["passed"], "graphics_fail": r["graphics_fail"],
                "text_control_fail": r["text_or_private_control_fail"],
                "attr_fail": r["dom_mask_attr_fail"]}
        if want("s3"):
            r = run_s3(h, stand, out)
            summary["results"]["s3"] = {k: v.get("ok", v.get("error")) if isinstance(v, dict) else v
                                       for k, v in r.items() if isinstance(v, dict)}
        if want("s4"):
            r = run_s4(h, stand, out)
            summary["results"]["s4"] = {
                "modules_live": r["modules_live"].get("ok"),
                "dpr2": r["dpr2"].get("ok"),
                "scope_change": r["scope_change_status"].get("ok")}
        if want("s5"):
            r = run_s5(h, stand, out)
            summary["results"]["s5"] = {k: v.get("ok") if isinstance(v, dict) else None
                for k, v in r.items() if isinstance(v, dict)}
        if want("s6"):
            r = run_s6(h, stand, out)
            summary["results"]["s6"] = r
        if want("performance"):
            r = run_candidate_performance(h, stand, out)
            summary["results"]["performance"] = {"startup": r["startup"]["summary"],
                "raf": r["scroll_run"]["perf"]["raf_interval_ms"],
                "long": r["scroll_run"]["perf"]["long_tasks_ms"],
                "input": r["scroll_run"]["perf"]["input_latency_ms"],
                "fxMetrics": r["scroll_run"]["perf"]["fxMetrics"],
                "blocks": r["scroll_run"]["perf"]["scrollBlocks"],
                "cache": r["scroll_run"]["perf"]["cacheSize"],
                "masked": r["scroll_run"]["perf"]["masks"]}
        if want("select"):
            r = run_candidate_scope_select(h, stand, out)
            summary["results"]["select"] = {"ok": r["ok"],
                "opening": {k: r["opening"].get(k) for k in ("roi_gate_all_ok","row_count","search_control_max_diff")},
                "real_selection": r["real_selection"].get("ok"),
                "native_select": r["native_single_select"].get("ok")}
        if want("qrng"):
            import candidate_qrng_ui
            r = candidate_qrng_ui.run_qrng_ui(h, candidate, out)
            summary["results"]["qrng"] = {"ok": r["ok"],
                "failed": [k for k, v in r["checks"].items() if not v.get("ok")]}
    summary["finished"] = cm.now_iso()
    cm.write_json(out / "candidate_run_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))




def run_candidate_scope_select(h, stand, out):
    result = {"scenario": "SELECT_scope_open_and_real_selection", "candidate_head": cm.git_rev(h.root),
              "at": cm.now_iso()}
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=2300, clock=True)
    cm.add_measure_style(page)
    page.click(".scope-trigger"); page.wait_for_timeout(20); cm.step_vclock(page, 2)
    N = 30; STEP = 33
    ons, offs, snaps = [], [], []
    selected = {}
    for fi in range(N):
        cm.step_vclock(page, STEP)
        snap = page.evaluate("""() => {
          const p=document.querySelector('#scope-panel');
          const pr=p?p.getBoundingClientRect():null;
          const rows=[...document.querySelectorAll('#scope-panel .scope-option')].map((el,i)=>{
            const r=el.getBoundingClientRect(); return {id:'scope.row.'+i, key:el.getAttribute('data-scope-key'),
              rect:[r.left,r.top,r.width,r.height], text:(el.innerText||'').replace(/\\s+/g,' ').trim().slice(0,60)};});
          const s=document.querySelector('#scope-panel input[type=search]');
          const sr=s?s.getBoundingClientRect():null;
          const eff=document.querySelector('.nc-scope-select-effect');
          const c=eff?eff.querySelector('canvas'):null;
          return {panel:pr?[pr.left,pr.top,pr.width,pr.height]:null, rows,
            search:sr?[sr.left,sr.top,sr.width,sr.height]:null,
            open:p?getComputedStyle(p).display!=='none':false,
            effCanvas:c?[c.width,c.height]:null, effRoot:!!eff,
            panelZ:p?getComputedStyle(p).zIndex:null,
            effZ:eff?getComputedStyle(eff).zIndex:null,
            trigger:(document.querySelector('.scope-trigger')||{}).innerText.replace(/\\s+/g,' ').trim()};
        }""")
        on, off = cm.capture_pair(page, cm.CONTROL_STYLE_SCOPE)
        ons.append(on); offs.append(off); snaps.append(snap)
        if fi in (0, 10, 29) and snap["panel"]:
            key = {0:"f00",10:"f10",29:"f29"}[fi]
            cm.save_jpeg(out / "raw" / "frames" / "select_candidate" / (key + "_A.jpg"), on)
            cm.save_jpeg(out / "raw" / "frames" / "select_candidate" / (key + "_B_control.jpg"), off)
            pr = snap["panel"]; pad=16
            reg=[max(0,pr[0]-pad),max(0,pr[1]-pad),
                 min(on.shape[1],pr[0]+pr[2]+pad)-max(0,pr[0]-pad),
                 min(on.shape[0],pr[1]+pr[3]+pad)-max(0,pr[1]-pad)]
            ca,_=cm.crop_rgb(on,reg); cb,_=cm.crop_rgb(off,reg)
            if ca is not None:
                cm.save_jpeg(out / "raw" / "crops" / ("select_cand_%s_A.jpg"%key), ca)
                cm.save_jpeg(out / "raw" / "crops" / ("select_cand_%s_B.jpg"%key), cb)
    on_arr=np.stack(ons); off_arr=np.stack(offs)
    diff=np.max(np.abs(on_arr.astype(np.int16)-off_arr.astype(np.int16)),axis=-1)
    first=snaps[0]
    report={}
    ids=[r["id"] for r in first["rows"]]
    for tid in ids:
        masks=np.zeros(on_arr.shape[:3],bool); valid=np.zeros(N,bool)
        for fi,snap in enumerate(snaps):
            row=next((r for r in snap["rows"] if r["id"]==tid),None)
            if row and snap["open"]:
                masks[fi]=cm.rect_mask(on_arr.shape[1:3],row["rect"],(0,0)); valid[fi]=True
        if valid.sum()<5: continue
        ent=roi_gate.assess(on_arr,off_arr,{tid:masks},{tid:valid})[tid]
        ratio=((diff>=12)&masks).sum((1,2))/np.maximum(masks.sum((1,2)),1)
        ent["peak"]=round(float(ratio[valid].max()),4)
        rowmeta=next(r for r in first["rows"] if r["id"]==tid)
        ent.update({"text":rowmeta["text"],"key":rowmeta["key"]})
        report[tid]=ent
    # search/outside controls
    search_max = 0.0
    for fi,snap in enumerate(snaps):
        if not snap["search"]: continue
        m=cm.rect_mask(on_arr.shape[1:3],snap["search"],(0,0))
        if m.any(): search_max=max(search_max,float(((diff[fi]>=12)&m).sum()/m.sum()))
    result["opening"] = {
        "panel": first["panel"], "rows": first["rows"], "row_count": len(ids),
        "effect_canvas": first["effCanvas"], "effect_root": first["effRoot"],
        "panel_z": first["panelZ"], "effect_z": first["effZ"],
        "roi_report": report,
        "roi_gate_all_ok": bool(report) and len(report)==len(ids) and all(v["ok"] for v in report.values()),
        "search_control_max_diff": round(search_max,4),
        "samples": N, "mode": "A normal, B same open menu coords with .nc-scope-select-effect hidden",
    }
    # Real selection: click option in open panel -> single value change, panel closes.
    before_trigger = first["trigger"]
    change_events = page.evaluate("""() => {
      window.__r05bSelChanges = [];
      const sel=document.querySelector('#scope-panel .scope-option[data-scope-key="-1001987654321"]');
      if (sel) document.querySelectorAll('.scope-wrap').forEach(w=>{});
      if (sel) sel.addEventListener('click', () => window.__r05bSelChanges.push('click-option'));
      return !!sel;
    }""")
    page.click('#scope-panel .scope-option[data-scope-key="-1001987654321"]')
    page.wait_for_timeout(500)
    after = page.evaluate("""() => ({
      panel:!!document.querySelector('#scope-panel'),
      trigger:(document.querySelector('.scope-trigger')||{}).innerText.replace(/\\s+/g,' ').trim(),
      badge:(document.querySelector('.scope-trigger .badge')||{}).innerText||'',
      changes: window.__r05bSelChanges || [],
      scopeEffectRoots: document.querySelectorAll('.nc-scope-select-effect').length,
      effectCanvas: (()=>{const c=document.querySelector('.nc-scope-select-effect canvas');return c?[c.width,c.height]:null})(),
    })""")
    # Reopen and choose back global via keyboard ArrowUp/Enter; no extra change per key
    page.click(".scope-trigger"); page.wait_for_timeout(400)
    # focus scope panel and use keyboard ArrowDown/Enter behavior through trigger key handling
    page.evaluate("() => { const t=document.querySelector('.scope-trigger'); if(t) t.focus(); }")
    page.keyboard.press("ArrowDown"); page.wait_for_timeout(150)
    # choose global by clicking option (keyboard path recorded separately via key hint)
    try:
        page.click('#scope-panel .scope-option[data-scope-key="global"]')
    except Exception:
        page.evaluate("() => { const b=document.querySelector('#scope-panel .scope-option[data-scope-key=\"global\"]'); if(b) b.click(); }")
    page.wait_for_timeout(450)
    back = page.evaluate("""() => ({
      trigger:(document.querySelector('.scope-trigger')||{}).innerText.replace(/\\s+/g,' ').trim(),
      panel:!!document.querySelector('#scope-panel'),
      effectRoots:document.querySelectorAll('.nc-scope-select-effect').length,
      masks:document.querySelectorAll('[data-nc-scroll-mask]').length})""")
    result["real_selection"] = {
        "before_trigger": before_trigger, "after_chat_select": after, "after_back_global": back,
        "ok": bool(after["trigger"].startswith("Т Тестовая") and not after["panel"] and
                   after["changes"] == ["click-option"] and back["trigger"].startswith("Весь бот") and
                   not back["panel"] and back["effectRoots"] <= 1),
        "errors": errs[:10],
    }
    ctx.close()
    # Native single select adapter interaction (Status activity select)
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=2200, clock=False)
    cm.add_measure_style(page)
    sel = page.evaluate("""() => {
      const el=document.querySelector('.viz-heat__select');
      const root=el?el.nextElementSibling:null;
      return {found:!!el, value:el?el.value:null, hidden:el?el.classList.contains('nc-native-select-hidden'):null,
              root: root?String(root.className):null, trigger: root?!!root.querySelector('.cui-ps-trigger'):false};
    }""")
    native_events = page.evaluate("""() => {
      window.__r05bNativeChanges=[];
      const el=document.querySelector('.viz-heat__select');
      if (el) el.addEventListener('change', () => window.__r05bNativeChanges.push(el.value));
      return !!el;
    }""")
    trig = page.locator('.viz-heat__select + .nc-native-select-root .cui-ps-trigger').first
    pick = {"picked": False}
    try:
        trig.scroll_into_view_if_needed(); trig.click(); page.wait_for_timeout(250)
        page.locator('.nc-native-select-root .cui-ps-option').filter(has_text='30 дн').last.click()
        page.wait_for_timeout(350)
        pick["picked"] = True
    except Exception as e:
        pick["error"] = cm.sanitize(str(e), 220)
    native_after = page.evaluate("""() => ({value:document.querySelector('.viz-heat__select')?.value,
      events:window.__r05bNativeChanges||[], hidden:document.querySelector('.viz-heat__select')?.classList.contains('nc-native-select-hidden'),
      roots:document.querySelectorAll('.nc-native-select-root').length})""")
    result["native_single_select"] = {
        "initial": sel, "pick": pick, "after": native_after,
        "ok": bool(sel["found"] and sel["hidden"] and sel["trigger"] and pick["picked"] and
                   native_after["value"] == "30" and native_after["events"] == ["30"]),
        "errors": errs[:10],
    }
    ctx.close()
    result["ok"] = bool(result["opening"]["roi_gate_all_ok"] and result["opening"]["search_control_max_diff"] < 0.015
                        and result["real_selection"]["ok"] and result["native_single_select"]["ok"])
    cm.write_json(out / "scope_select_candidate.json", result)
    return result


if __name__ == "__main__":
    main()
