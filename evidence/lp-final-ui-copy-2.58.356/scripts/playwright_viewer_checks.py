#!/usr/bin/env python3
"""Playwright Chromium checks over the local Telegram simulator viewer HTML."""
from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
PNG_DIR = EVIDENCE / "png"
VIEWPORTS = (("desktop1440", 1440, 900), ("mobile390", 390, 844))
FORBIDDEN = ("price_xtr", "payable_price", "owner_privilege", "undefined",
             "NaN", "[object", "data-shop-", "sp:")


def main() -> int:
    manifest = json.loads((JSON_DIR / "rendered_runs.json").read_text(
        encoding="utf-8"))
    checks: list[dict] = []
    shots: list[str] = []
    page_errors_all: list[str] = []
    console_errors_all: list[str] = []

    def check(name, ok, detail=None):
        ok = bool(ok)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print(f"FAIL {name}: {str(detail)[:500]}")
        return ok

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            for item in manifest["runs"]:
                html_path = (EVIDENCE / item["html"]).resolve()
                for label, width, height in VIEWPORTS:
                    ctx = browser.new_context(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1, is_mobile=width < 500,
                        has_touch=width < 500)
                    page = ctx.new_page()
                    page_errors: list[str] = []
                    console_errors: list[str] = []
                    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
                    page.on("console", lambda m: console_errors.append(m.text)
                            if m.type == "error" else None)
                    page.goto(html_path.as_uri(), wait_until="networkidle")
                    page.wait_for_timeout(250)
                    info = page.evaluate(r"""(() => {
                      const transcript = document.querySelector('#transcript');
                      const clone = transcript ? transcript.cloneNode(true) : null;
                      if (clone) clone.querySelectorAll(
                        'details.tech, details.msg-raw').forEach(e => e.remove());
                      const kbd = [...document.querySelectorAll('#transcript .kbd-btn')].map(el => {
                        const r = el.getBoundingClientRect();
                        return {text: (el.innerText || '').trim(),
                                left: r.left, right: r.right,
                                clipped: el.scrollWidth > el.clientWidth + 1
                                  || el.scrollHeight > el.clientHeight + 1};
                      });
                      return {
                        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                        transcriptText: clone ? clone.innerText : '',
                        kbd,
                        badge: (document.querySelector('.badge.sim') || {}).innerText || '',
                        banner: (document.querySelector('.sim-banner') || {}).innerText || '',
                        verdict: (document.querySelector('#verdict-badge') || {}).innerText || '',
                        errors: (document.querySelector('#errors-body') || {}).innerText || '',
                        messageCount: document.querySelectorAll('#transcript .item').length,
                      };
                    })()""")
                    prefix = f"viewer.{label}"
                    text = info["transcriptText"]
                    check(f"{prefix}.no_doc_overflow", info["docOverflow"] <= 1,
                          info["docOverflow"])
                    check(f"{prefix}.simulation_badge",
                          "не реальный Telegram" in info["badge"]
                          and "виртуальный чат" in info["banner"],
                          {"badge": info["badge"], "banner": info["banner"][:160]})
                    check(f"{prefix}.verdict_pass", "PASS" in info["verdict"]
                          or "Пройдено" in info["verdict"], info["verdict"])
                    check(f"{prefix}.messages_rendered", info["messageCount"] >= 5,
                          info["messageCount"])
                    check(f"{prefix}.canonical_star_rendered",
                          "★" in text and "⭐" not in text,
                          {"has_star": "★" in text, "has_legacy": "⭐" in text})
                    check(f"{prefix}.buttons_canonical_star",
                          any("★" in b["text"] for b in info["kbd"])
                          and all("⭐" not in b["text"] for b in info["kbd"])
                          and all(not b["clipped"] for b in info["kbd"]),
                          info["kbd"])
                    check(f"{prefix}.no_forbidden_tokens",
                          not any(tok in text for tok in FORBIDDEN),
                          [tok for tok in FORBIDDEN if tok in text])
                    check(f"{prefix}.no_page_errors", not page_errors,
                          page_errors[:4])
                    check(f"{prefix}.no_console_errors", not console_errors,
                          console_errors[:4])
                    page_errors_all += page_errors
                    console_errors_all += console_errors
                    shot_path = PNG_DIR / f"pw-viewer-{item['scenario']}-{label}.png"
                    page.screenshot(path=str(shot_path), full_page=True)
                    shots.append(str(shot_path.relative_to(EVIDENCE)))
                    ctx.close()
        finally:
            browser.close()

    result = {
        "driver": "playwright-chromium (fresh local headless Chromium)",
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "failed": sum(1 for c in checks if not c["ok"]),
        "screenshots": shots,
        "page_errors": page_errors_all,
        "console_errors": console_errors_all,
        "note": "Local read-only simulator viewer; NOT official Telegram client.",
    }
    (JSON_DIR / "playwright_viewer_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    lines = [f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}"
             + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:300]}")
             for c in checks]
    lines.append(f"TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    (CHECKS_DIR / "playwright-viewer.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(f"PW_VIEWER_TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
