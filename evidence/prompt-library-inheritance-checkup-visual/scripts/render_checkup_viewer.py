#!/usr/bin/env python3
"""Deterministic checkup message isolated viewer render (evidence-only)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", default=str(EVIDENCE / "raw" / "checkup_message_viewer.html"))
    ap.add_argument("--shots", default=str(EVIDENCE / "shots"))
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    html_path = Path(args.html).resolve()
    shots = Path(args.shots)
    checks = []
    views = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height, label in ((1440, 900, "1440x900"),
                                     (390, 844, "390x844"),
                                     (320, 640, "320x640")):
            ctx = browser.new_context(viewport={"width": width, "height": height},
                                      is_mobile=width <= 430,
                                      has_touch=width <= 430)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text)
                    if m.type == "error" else None)
            page.goto(html_path.as_uri(), wait_until="load")
            m = page.evaluate(
                """() => {
                    const b = document.getElementById('msg');
                    const cs = getComputedStyle(b);
                    const r = b.getBoundingClientRect();
                    const txt = b.textContent || '';
                    return {
                      len: txt.length,
                      text: txt,
                      hscroll: document.documentElement.scrollWidth - window.innerWidth,
                      rect: {left:+r.left.toFixed(1), right:+r.right.toFixed(1),
                             width:+r.width.toFixed(1), height:+r.height.toFixed(1)},
                      fontSize: cs.fontSize, lineHeight: cs.lineHeight,
                      whiteSpace: cs.whiteSpace,
                      overflowWrap: cs.overflowWrap,
                      clipped: b.scrollWidth > b.clientWidth + 1
                               || b.scrollHeight > b.clientHeight + 1,
                    };
                }""")
            checks.append({"name": f"{label}: no horizontal overflow",
                           "ok": m["hscroll"] <= 1, "details": m["hscroll"]})
            checks.append({"name": f"{label}: bubble inside viewport",
                           "ok": m["rect"]["left"] >= 0
                           and m["rect"]["right"] <= width + 1,
                           "details": m["rect"]})
            checks.append({"name": f"{label}: message not clipped",
                           "ok": not m["clipped"], "details": m["clipped"]})
            checks.append({"name": f"{label}: readable text style",
                           "ok": float(m["fontSize"].replace("px", "")) >= 14
                           and m["lineHeight"] not in ("normal", ""),
                           "details": {"fontSize": m["fontSize"],
                                       "lineHeight": m["lineHeight"]}})
            checks.append({"name": f"{label}: no raw tool marker in public text",
                           "ok": "STRUCTURED_TOOL_RAW_MARKER" not in m["text"]
                           and "raw_field" not in m["text"],
                           "details": "clean"})
            checks.append({"name": f"{label}: no console/page errors",
                           "ok": not errors, "details": errors})
            page.screenshot(path=str(shots / f"checkup_message_{label}.png"),
                            full_page=True)
            views.append({"label": label, "metrics": {k: m[k] for k in (
                "len", "hscroll", "rect", "fontSize", "lineHeight",
                "whiteSpace", "overflowWrap", "clipped")}})
            ctx.close()
        browser.close()
    out = {"viewer": str(html_path), "views": views, "checks": checks,
           "total_checks": len(checks),
           "failed_checks": sum(1 for c in checks if not c["ok"])}
    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print("CHECKS=%d FAILED=%d" % (len(checks), out["failed_checks"]))
    for c in checks:
        if not c["ok"]:
            print("FAIL:", c["name"], c["details"])
    return 1 if out["failed_checks"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
