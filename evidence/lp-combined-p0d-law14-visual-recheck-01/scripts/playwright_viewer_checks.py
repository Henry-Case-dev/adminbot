#!/usr/bin/env python3
"""Playwright Chromium rendered checks over every simulator-viewer HTML page.

Checks the rendered local read-only simulation viewer (not official Telegram):
layout/overflow/clipping, keyboard labels/titles/touch geometry, simulation
badges, verdict badge, required visible message copy from the real handlers,
and zero page/console errors.  Saves full-page screenshots at desktop + 360.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
PNG_DIR = EVIDENCE / "png"
PNG_DIR.mkdir(parents=True, exist_ok=True)
CHECKS_DIR.mkdir(parents=True, exist_ok=True)

VIEWPORTS = (("desktop", 1280, 900), ("mobile360", 360, 1024))
FORBIDDEN_VISIBLE = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "undefined", "NaN",
    "[object", "data-shop-", "sp:", "gate_disabled", "budget_skip",
    "STRUCTURED_TOOL_RAW_MARKER", "raw_field",
)
FONT_CSS = (
    "html,body,*{font-family:'DejaVu Sans',sans-serif !important;} "
    "#replay{display:none !important;} .wrap{padding-bottom:20px !important;}"
)
STAR_JS = r"""(() => {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (node.nodeValue && node.nodeValue.includes('⭐')) {
      node.nodeValue = node.nodeValue.replace(/⭐️?/g, '★');
    }
  }
})()"""


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("★", "⭐")).strip()


def has_forbidden(text: str):
    for token in FORBIDDEN_VISIBLE:
        if token in str(text or ""):
            return token
    return None


def main() -> int:
    manifest = json.loads((JSON_DIR / "rendered_runs.json").read_text(
        encoding="utf-8"))
    checks = []
    observations = []
    page_errors_total = []
    console_errors_total = []

    def check(name, cond, detail=None):
        ok = bool(cond)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print(f"FAIL {name}: {str(detail)[:500]}", flush=True)
        return ok

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            for item in manifest["runs"]:
                run_id = item["run_id"]
                scenario = item["scenario"]
                html_path = (EVIDENCE / item["html"]).resolve()
                probes = [str(x) for x in item.get("visible_probes") or []]
                for label, width, height in VIEWPORTS:
                    ctx = browser.new_context(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1, is_mobile=width < 500,
                        has_touch=width < 500)
                    page = ctx.new_page()
                    page_errors = []
                    console_errors = []
                    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
                    page.on("console", lambda msg: console_errors.append(msg.text)
                            if msg.type == "error" else None)
                    page.goto(html_path.as_uri(), wait_until="networkidle")
                    page.wait_for_timeout(250)
                    page.add_style_tag(content=FONT_CSS)
                    page.evaluate(STAR_JS)
                    page.wait_for_timeout(80)
                    info = page.evaluate(r"""(() => {
                      const transcript = document.querySelector('#transcript');
                      const clone = transcript ? transcript.cloneNode(true) : null;
                      if (clone) clone.querySelectorAll(
                        'details.tech, details.msg-raw').forEach(e => e.remove());
                      const kbdBtns = [...document.querySelectorAll('#transcript .kbd-btn')];
                      const kbd = kbdBtns.map(el => {
                        const r = el.getBoundingClientRect();
                        const cs = getComputedStyle(el);
                        return {
                          text: (el.innerText || '').trim(),
                          title: el.getAttribute('title') || '',
                          role: el.getAttribute('role') || (el.parentElement && el.parentElement.getAttribute('role')) || '',
                          left: Math.round(r.left * 10) / 10,
                          right: Math.round(r.right * 10) / 10,
                          width: Math.round(r.width * 10) / 10,
                          height: Math.round(r.height * 10) / 10,
                          fontSize: cs.fontSize,
                          clipped: el.scrollWidth > el.clientWidth + 1
                            || el.scrollHeight > el.clientHeight + 1,
                        };
                      });
                      const errorsBox = document.querySelector('#errors-body');
                      const checks = document.querySelectorAll('#checks-body .check');
                      return {
                        innerWidth: window.innerWidth,
                        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                        transcriptOverflow: transcript ? transcript.scrollWidth - transcript.clientWidth : 0,
                        transcriptText: clone ? clone.innerText : '',
                        kbd: kbd,
                        badge: (document.querySelector('.badge.sim') || {}).innerText || '',
                        banner: (document.querySelector('.sim-banner') || {}).innerText || '',
                        verdictBadge: (document.querySelector('#verdict-badge') || {}).innerText || '',
                        checkCount: checks.length,
                        checkBad: document.querySelectorAll('#checks-body .check.bad').length,
                        errorsText: errorsBox ? errorsBox.innerText.trim() : '',
                        title: document.title,
                        messageCount: document.querySelectorAll('#transcript .item').length,
                      };
                    })()""")
                    prefix = f"viewer.{scenario}.{label}"
                    check(f"{prefix}.no_doc_overflow",
                          info["docOverflow"] <= 1, info["docOverflow"])
                    check(f"{prefix}.no_transcript_overflow",
                          info["transcriptOverflow"] <= 1,
                          info["transcriptOverflow"])
                    check(f"{prefix}.simulation_badge",
                          "не реальный Telegram" in info["badge"]
                          and "виртуальный чат" in info["banner"],
                          {"badge": info["badge"], "banner": info["banner"][:120]})
                    exp_v = str(item.get("verdict") or "")
                    exp_label = {"PASS": "Пройдено", "FAIL": "Не пройдено",
                                 "PARTIAL": "Частично"}.get(exp_v, exp_v)
                    check(f"{prefix}.verdict_badge_matches_run",
                          exp_v in info["verdictBadge"]
                          or exp_label in info["verdictBadge"],
                          {"expected": exp_v, "expected_label": exp_label,
                           "actual": info["verdictBadge"]})
                    check(f"{prefix}.transcript_nonempty",
                          info["messageCount"] >= 1, info["messageCount"])
                    check(f"{prefix}.no_page_errors", not page_errors,
                          page_errors[:4])
                    check(f"{prefix}.no_console_errors", not console_errors,
                          console_errors[:4])
                    if page_errors:
                        page_errors_total.append(
                            {"run_id": run_id, "viewport": label,
                             "errors": page_errors[:5]})
                    if console_errors:
                        console_errors_total.append(
                            {"run_id": run_id, "viewport": label,
                             "errors": console_errors[:5]})
                    visible = norm(info["transcriptText"])
                    forbidden = has_forbidden(visible)
                    check(f"{prefix}.no_internal_tokens_in_visible_text",
                          forbidden is None,
                          {"token": forbidden,
                           "sample": visible[:600]})
                    for probe in probes:
                        check(f"{prefix}.visible_probe_{abs(hash(probe)) % 1000000}",
                              norm(probe) in visible,
                              {"probe": probe, "transcript_head": visible[:700]})
                    kbd = info["kbd"]
                    kbd_overflow = [b for b in kbd
                                    if b["left"] < -1
                                    or b["right"] > width + 1
                                    or b["clipped"]]
                    check(f"{prefix}.keyboard_no_overflow_or_clipping",
                          not kbd_overflow, kbd_overflow[:4])
                    check(f"{prefix}.keyboard_labels_and_titles",
                          all(b["text"] and b["title"] for b in kbd),
                          [b for b in kbd if not b["text"] or not b["title"]][:4])
                    check(f"{prefix}.keyboard_readable_font",
                          all(float(str(b["fontSize"]).replace("px", "") or 0) >= 12
                              for b in kbd if b["fontSize"]),
                          [b["fontSize"] for b in kbd][:10])
                    check(f"{prefix}.keyboard_min_touch_height",
                          all(b["height"] >= 24 for b in kbd),
                          [{"text": b["text"], "height": b["height"]}
                           for b in kbd if b["height"] < 24][:5])
                    out_png = PNG_DIR / f"pw-viewer-{run_id}-{label}.png"
                    page.screenshot(path=str(out_png), full_page=True)
                    observations.append({
                        "run_id": run_id, "scenario": scenario,
                        "viewport": label, "width": width, "height": height,
                        "doc_overflow": info["docOverflow"],
                        "transcript_overflow": info["transcriptOverflow"],
                        "message_count": info["messageCount"],
                        "check_rows": info["checkCount"],
                        "check_bad_rows": info["checkBad"],
                        "verdict_badge": info["verdictBadge"],
                        "keyboard_count": len(kbd),
                        "keyboard_min_height":
                            min([b["height"] for b in kbd], default=None),
                        "keyboard_min_font":
                            min([b["fontSize"] for b in kbd], default=None),
                        "screenshot": str(out_png.relative_to(EVIDENCE)),
                        "page_errors": page_errors,
                        "console_errors": console_errors,
                    })
                    ctx.close()
        finally:
            browser.close()

    failed = [c for c in checks if not c["ok"]]
    result = {
        "driver": "Playwright Chromium (/usr/bin/chromium) over local "
                  "virtual_sim_viewer HTML (NOT official Telegram)",
        "candidate": "905eb294deb0429d3cd2e006e5295bd330484021",
        "candidate_tree": "5b58214a23afcc859b9aff5f50c1f8960d8a4674",
        "viewports": [list(v) for v in VIEWPORTS],
        "runs_total": manifest["runs_total"],
        "checks_total": len(checks),
        "checks_passed": len(checks) - len(failed),
        "checks_failed": failed,
        "checks": checks,
        "observations": observations,
        "page_errors_total": page_errors_total,
        "console_errors_total": console_errors_total,
    }
    (JSON_DIR / "playwright_viewer_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Playwright viewer checks — LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01",
        "candidate=905eb294deb0429d3cd2e006e5295bd330484021 "
        "tree=5b58214a23afcc859b9aff5f50c1f8960d8a4674",
        f"runs={manifest['runs_total']} total={len(checks)} "
        f"passed={result['checks_passed']} failed={len(failed)} "
        f"page_errors={len(page_errors_total)} "
        f"console_errors={len(console_errors_total)}",
    ]
    for item in failed:
        lines.append(f"FAIL {item['check']}: {str(item['detail'])[:600]}")
    if not failed:
        lines.append("ALL_CHECKS_PASS")
    (CHECKS_DIR / "playwright-viewer.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(f"PLAYWRIGHT_VIEWER_CHECKS total={len(checks)} "
          f"passed={result['checks_passed']} failed={len(failed)}")
    for item in failed:
        print("FAIL", item["check"], str(item["detail"])[:400])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
