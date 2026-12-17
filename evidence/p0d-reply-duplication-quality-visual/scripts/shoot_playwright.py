#!/usr/bin/env python3
"""Playwright Chromium rendered checks for the virtual-sim viewer HTML."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EVIDENCE = Path(__file__).resolve().parents[1]
CHROMIUM = "/usr/bin/chromium"
VIEWPORTS = [
    ("desktop-1280x900", 1280, 900),
    ("mobile-390x844", 390, 844),
    ("narrow-320x640", 320, 640),
]
RUNS = ("main", "technical")


def main() -> int:
    manifest = json.loads(
        (EVIDENCE / "json" / "run_manifest.json").read_text(encoding="utf-8"))
    png_dir = EVIDENCE / "png"
    png_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROMIUM,
                                     args=["--no-sandbox"])
        try:
            for key in RUNS:
                run_id = manifest["results"][key]["run_id"]
                html = EVIDENCE / "render" / f"{key}-{run_id}.html"
                for label, width, height in VIEWPORTS:
                    page = browser.new_page(
                        viewport={"width": width, "height": height})
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.goto(html.as_uri())
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(150)
                    metrics = page.evaluate("""() => {
                        const root = document.documentElement;
                        const body = document.body;
                        const transcript = document.querySelector('#transcript');
                        const badge = document.querySelector('.badge.sim');
                        const banner = document.querySelector('.sim-banner');
                        const checkRows = document.querySelectorAll('li.check');
                        const okRows = document.querySelectorAll('li.check.ok');
                        const badRows = document.querySelectorAll('li.check.bad');
                        const items = Array.from(document.querySelectorAll('#transcript .item'));
                        return {
                            viewport: {w: window.innerWidth, h: window.innerHeight},
                            docScrollWidth: root.scrollWidth,
                            docClientWidth: root.clientWidth,
                            bodyScrollWidth: body.scrollWidth,
                            bodyClientWidth: body.clientWidth,
                            horizontalOverflow: root.scrollWidth > root.clientWidth + 1,
                            badgeText: badge ? badge.textContent.trim() : '',
                            bannerText: banner ? banner.textContent.trim().slice(0, 120) : '',
                            transcriptText: transcript ? transcript.innerText : '',
                            itemCount: items.length,
                            botItems: document.querySelectorAll('#transcript .item.msg.bot').length,
                            incomingItems: document.querySelectorAll('#transcript .item.msg.incoming').length,
                            checkCount: checkRows.length,
                            checkOk: okRows.length,
                            checkBad: badRows.length,
                            pollCards: document.querySelectorAll('#transcript .item.poll').length,
                            keyboardsVisible: document.querySelectorAll('#transcript .kbd').length,
                        };
                    }""")
                    full_path = png_dir / f"{key}-{label}-full.png"
                    page.screenshot(path=str(full_path), full_page=True)
                    transcript = page.locator("#transcript")
                    transcript_path = png_dir / f"{key}-{label}-transcript.png"
                    transcript.screenshot(path=str(transcript_path))
                    stage = {
                        "run_key": key,
                        "run_id": run_id,
                        "viewport_label": label,
                        "html": html.name,
                        "metrics": metrics,
                        "page_errors": errors,
                        "full_screenshot": str(full_path.relative_to(EVIDENCE)),
                        "transcript_screenshot": str(
                            transcript_path.relative_to(EVIDENCE)),
                    }
                    results.append(stage)
                    page.close()
        finally:
            browser.close()
    out = EVIDENCE / "json" / "playwright-render-check.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
