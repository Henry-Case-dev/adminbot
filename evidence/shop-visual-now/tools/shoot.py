"""Screenshot the genuine rendered pages at representative widths."""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROMIUM = "/usr/bin/chromium"
SIZES = [("desktop-1280", 1280, 900), ("mobile-390", 390, 844),
         ("narrow-320", 320, 640)]


def shoot(html: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROMIUM,
                                     args=["--no-sandbox"])
        for label, width, height in SIZES:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(html.as_uri())
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(out_dir / f"{html.stem}-{label}.png"),
                            full_page=True)
            card = page.locator("#transcript")
            card.screenshot(path=str(
                out_dir / f"{html.stem}-{label}-transcript.png"))
            page.close()
        browser.close()


def main() -> int:
    html = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2])
    shoot(html, out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
