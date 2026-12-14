#!/usr/bin/env python3
"""Render the captured 255a8d14 previews at 320 and 1280 px.

The entries come from the candidate-bound J1 run (paid live L1 card) and the
same candidate's real ``preview_view`` for the free and until-only deadline
surfaces.  Rendering uses the candidate's existing virtual-chat renderer and
local Chromium; it is not a claim about the official Telegram client.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(args.candidate).resolve()))
    from tools.virtual_sim_viewer.render import _STYLE, render_item
    from playwright.sync_api import sync_playwright

    evidence = Path(args.evidence).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads((evidence / "visual_entries_j1.json").read_text(
        encoding="utf-8"))
    if not data:
        raise SystemExit("no visual entries")

    internal = re.compile(
        r"(?:sp:[a-z]|\b[a-z]+_[a-z_]+\b|\{[^}]*\}|"
        r"\b[0-9a-f]{8,}\b|order_id|directive|refund_attention|stars_paid|"
        r"task_runs_incomplete|awaiting_payment|enabled|disabled)", re.I)
    report = {"entries": [], "widths": [320, 1280],
              "candidate": str(Path(args.candidate).resolve())}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        try:
            for index, entry in enumerate(data, 1):
                name = re.sub(r"[^A-Za-z0-9_.-]+", "-",
                              str(entry.get("name") or f"entry-{index}"))
                item = {
                    "seq": index,
                    "category": "bot",
                    "type": str(entry.get("kind") or "message_sent"),
                    "message_id": entry.get("message_id") or f"m{index}",
                    "text": str(entry.get("text") or ""),
                    "keyboard": entry.get("keyboard") or [],
                }
                html = ("<!doctype html><html lang=ru><head><meta charset=utf-8>"
                        "<style>" + _STYLE + "</style></head><body>"
                        '<div class="wrap">' + render_item(item, {}) +
                        "</div></body></html>")
                (out / f"{name}.html").write_text(html, encoding="utf-8")
                record = {"name": name, "text": item["text"],
                          "keyboard": item["keyboard"], "screens": {}}
                for width in (320, 1280):
                    page = browser.new_page(viewport={"width": width,
                                                      "height": 900})
                    page.set_content(html)
                    overflow = page.evaluate(
                        'Array.from(document.querySelectorAll("div,span"))'
                        '.filter(x=>x.clientWidth && x.scrollWidth>x.clientWidth+1)'
                        '.map(x=>x.className||x.tagName)')
                    scroll = page.evaluate(
                        "document.documentElement.scrollWidth")
                    shot = out / f"{name}-{width}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    viewport = int(page.viewport_size["width"])
                    page.close()
                    record["screens"][str(width)] = {
                        "scrollWidth": int(scroll),
                        "viewport": viewport,
                        "overflow": overflow,
                        "path": shot.name,
                    }
                hits = sorted(set(internal.findall(item["text"])))
                record["internal_tokens_in_visible_text"] = hits
                report["entries"].append(record)
        finally:
            browser.close()
    (out / "rendered.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    for record in report["entries"]:
        for width, screen in record["screens"].items():
            assert not screen["overflow"], (
                f"{record['name']} {width}: overflow {screen['overflow']}")
            assert screen["scrollWidth"] == screen["viewport"], (
                f"{record['name']} {width}: scrollWidth "
                f"{screen['scrollWidth']} != viewport {screen['viewport']}")
    assert not report["entries"][0]["internal_tokens_in_visible_text"]
    print(json.dumps({"entries": len(report["entries"]),
                      "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
