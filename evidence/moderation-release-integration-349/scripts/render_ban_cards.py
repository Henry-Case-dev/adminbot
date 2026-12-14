#!/usr/bin/env python3
"""Playwright checks for candidate-bound ban/unban mapping cards."""
from __future__ import annotations

import functools
import http.server
import json
import re
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1]
BASE = OUT / "moderation/ban_unban"
HTML = BASE / "html"
PNG = BASE / "png"
JSON = BASE / "json"
WIDTHS = ((360, 1024), (1024, 1024))
FORBIDDEN = [
    "fingerprint", "capability", "target_user_id", "callback_data",
    "session_id", "order_id", "vote_id", "payload", "shopmod:", "sp:ic",
    "sp:ie", "sp:ix", "NULL", "None", "json",
]
HEX_ID = re.compile(r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)

DOM_JS = r"""
() => {
  const vw = innerWidth;
  const visible = (el) => { const s=getComputedStyle(el), r=el.getBoundingClientRect(); return s.display!=='none'&&s.visibility!=='hidden'&&parseFloat(s.opacity||'1')>0&&r.width>0&&r.height>0; };
  const overflowNodes = [...document.querySelectorAll('body *')].filter(el => visible(el) && !['SCRIPT','STYLE'].includes(el.tagName)).map(el => ({el, r: el.getBoundingClientRect()})).filter(({r}) => r.right > vw + 0.5 || r.left < -0.5).map(({el}) => ({tag: el.tagName, cls: String(el.className||''), text: (el.innerText||'').trim().slice(0,60)}));
  const buttons = [...document.querySelectorAll('button')].map(el => ({tag:el.tagName, type:el.getAttribute('type'), text:(el.innerText||'').trim(), callback:el.getAttribute('data-callback'), visible:visible(el), clipped:el.scrollWidth>el.clientWidth+1||el.scrollHeight>el.clientHeight+1}));
  return {vw, docScrollWidth:document.documentElement.scrollWidth, clientWidth:document.documentElement.clientWidth, bodyScrollWidth:document.body.scrollWidth, overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth, bodyOverflow:document.body.scrollWidth>document.documentElement.clientWidth, overflowNodes, buttons, visibleText:document.body.innerText, bodyData:{card:document.body.getAttribute('data-card'), candidate:document.body.getAttribute('data-candidate'), version:document.body.getAttribute('data-version')}};
}
"""


def serve(directory: Path):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def main() -> int:
    cards = json.loads((BASE / "cards.json").read_text(encoding="utf-8"))
    PNG.mkdir(parents=True, exist_ok=True)
    JSON.mkdir(parents=True, exist_ok=True)
    server, _ = serve(HTML)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    summary = {"engine": "Playwright Chromium", "candidate": cards["candidate"],
               "version": cards["version"], "checks": [], "screenshots": [],
               "failures": []}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True,
                                         executable_path="/usr/bin/chromium",
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            summary["chromium_version"] = browser.version
            for card in cards["cards"]:
                for width, height in WIDTHS:
                    page = browser.new_page(viewport={"width": width, "height": height},
                                            device_scale_factor=1, color_scheme="dark", locale="ru-RU")
                    result = {"card": card["id"], "width": width, "height": height, "failures": []}
                    try:
                        page.goto(f"{base}/{card['id']}.html", wait_until="load", timeout=60000)
                        page.wait_for_timeout(100)
                        dom = page.evaluate(DOM_JS)
                        visible = dom["visibleText"]
                        forbidden = [t for t in FORBIDDEN
                                     if re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", visible, re.I)]
                        if "{" in visible or "}" in visible:
                            forbidden.append("json-brace")
                        hex_hits = HEX_ID.findall(visible)
                        missing = [w for w in card["expected_contains"] if w not in visible]
                        labels = [b["text"] for b in dom["buttons"]]
                        checks = {
                            "viewport": dom["vw"] == width,
                            "candidate_version_match": dom["bodyData"] == {
                                "card": card["id"], "candidate": cards["candidate"],
                                "version": cards["version"]},
                            "not_official_client_label_visible": (
                                "не официальный клиент Telegram" in visible),
                            "no_document_overflow": not dom["overflow"],
                            "no_body_overflow": not dom["bodyOverflow"],
                            "no_overflow_nodes": not dom["overflowNodes"],
                            "buttons_are_real": all(
                                b["tag"] == "BUTTON" and b["type"] == "button"
                                and b["visible"] for b in dom["buttons"]),
                            "buttons_not_clipped": all(
                                not b["clipped"] for b in dom["buttons"]),
                            "buttons_match_expected": labels == card["expected_buttons"],
                            "no_internal_tokens": not forbidden,
                            "no_service_hex_ids": not hex_hits,
                            "expected_text_present": not missing,
                        }
                        shot = PNG / f"{card['id']}-{width}.png"
                        page.screenshot(path=str(shot), full_page=True)
                        result.update({"checks": checks,
                                       "screenshot": str(shot.relative_to(OUT)),
                                       "dom": {"vw": dom["vw"],
                                               "docScrollWidth": dom["docScrollWidth"],
                                               "clientWidth": dom["clientWidth"],
                                               "overflowNodes": dom["overflowNodes"],
                                               "buttons": dom["buttons"],
                                               "visibleText": visible,
                                               "forbidden_hits": forbidden,
                                               "service_hex_ids": hex_hits,
                                               "missing_expected_text": missing}})
                        result["failures"] = [k for k, v in checks.items() if not v]
                    except Exception as exc:  # noqa: BLE001
                        result["failures"] = ["exception"]
                        result["error"] = f"{type(exc).__name__}: {exc}"
                    finally:
                        page.close()
                    json_path = JSON / f"{card['id']}-{width}.json"
                    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    summary["checks"].append({"card": card["id"], "width": width,
                                              "pass": not result["failures"],
                                              "failures": result["failures"],
                                              "screenshot": result.get("screenshot")})
                    if result.get("screenshot"):
                        summary["screenshots"].append(result["screenshot"])
                    if result["failures"]:
                        summary["failures"].append({"card": card["id"], "width": width,
                                                    "failures": result["failures"]})
            browser.close()
    finally:
        server.shutdown(); server.server_close()
    summary["counts"] = {"cards": len(cards["cards"]), "widths": len(WIDTHS),
                         "checks": len(summary["checks"]),
                         "passed": sum(1 for c in summary["checks"] if c["pass"]),
                         "failed": len(summary["failures"]),
                         "screenshots": len(summary["screenshots"])}
    summary["verdict"] = "PASS" if not summary["failures"] else "FAIL"
    (BASE / "checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": summary["verdict"], "counts": summary["counts"],
                      "failures": summary["failures"], "chromium": summary.get("chromium_version")},
                     ensure_ascii=False, indent=2))
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
