#!/usr/bin/env python3
"""Render actual captured preview/result card texts at 360/1024.

Local Telegram-like rendering only — not the official Telegram client.  Every
image carries an explicit disclaimer.  Reads real product text/buttons from
the executor reports in this evidence directory.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
A = json.loads((ROOT / "raw/full_path_report.json").read_text(encoding="utf-8"))
B = json.loads((ROOT / "raw/media_p3_report.json").read_text(encoding="utf-8"))
OUT = ROOT / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

FORBIDDEN = re.compile(
    r"\b(media_restrict|media_allow|target_user_id|until_date|stars_paid|"
    r"delivered|admin_bypass|sp:ic|sp:ix|sp:ie|intake_preview|applied|"
    r"condition_not_applicable|target_not_member|enum|null|None)\b", re.I)
DISCLAIMER = ("Виртуальная тестовая · локальный рендер фактического текста и "
              "кнопок. Не официальный клиент Telegram.")


def _allowed_html(text: str) -> str:
    raw = str(text or "")
    safe = html.escape(raw)
    for tag in ("b", "i", "code", "pre"):
        safe = safe.replace(f"&lt;{tag}&gt;", f"<{tag}>")
        safe = safe.replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    return safe


def _card_data():
    a_prev = A["cases"]["preview"]
    a_ex = A["cases"]["executed"]
    b_p2 = B["cases"]["p2_preview"]
    b_p3 = B["cases"]["p3_preview"]
    b_e3 = B["cases"]["p3_executed"]
    stale = A["cases"]["stale_fingerprint"]
    neg_nt = A["cases"]["negative_no_target"]
    return {
        "a-full-path-preview": {
            "label": "A · предпросмотр модерации (mute, 75 XTR)",
            "text": a_prev.get("card_text") or "",
            "buttons": a_prev.get("card_buttons") or [],
        },
        "a-full-path-result": {
            "label": "A · результат голосования и применения (mute)",
            "text": (a_ex.get("public_result_message") or {}).get("text") or "",
            "buttons": [],
        },
        "a-stale-updated-preview": {
            "label": "A · обновлённый предпросмотр после смены срока (2 часа)",
            "text": stale.get("changed_card_text") or "",
            "buttons": stale.get("changed_buttons") or [],
        },
        "a-no-target-question": {
            "label": "A · уточнение без цели (негативный контроль)",
            "text": neg_nt.get("card_text") or "",
            "buttons": neg_nt.get("card_buttons") or [],
        },
        "b-p2-media-restrict-preview": {
            "label": "B · P2 предпросмотр запрета медиа (75 XTR)",
            "text": b_p2.get("card_text") or "",
            "buttons": b_p2.get("card_buttons") or [],
        },
        "b-p3-media-allow-preview": {
            "label": "B · P3 предпросмотр снятия запрета медиа (75 XTR)",
            "text": b_p3.get("card_text") or "",
            "buttons": b_p3.get("card_buttons") or [],
        },
        "b-p3-media-allow-result": {
            "label": "B · P3 результат снятия запрета медиа",
            "text": (b_e3.get("public_result_message") or {}).get("text") or "",
            "buttons": [],
        },
    }


def page_html(label: str, text: str, buttons: list[dict]) -> str:
    rows = "".join(
        f'<div class="btn">{html.escape(str(b.get("text") or ""))}</div>'
        for b in buttons if str(b.get("text") or "").strip())
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:#0e1621; color:#e9eef5;
  font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  padding:14px; }}
.chat {{ max-width:100%; display:flex; flex-direction:column; gap:8px; }}
.meta {{ color:#8fa3b8; font-size:12px; overflow-wrap:anywhere; }}
.disclaimer {{ color:#f0b86e; font-size:12px; margin-bottom:6px;
  overflow-wrap:anywhere; }}
.bubble {{ background:#182533; border-radius:14px; padding:10px 12px;
  white-space:pre-wrap; overflow-wrap:anywhere; }}
.keyboard {{ display:flex; flex-direction:column; gap:6px; }}
.btn {{ background:#22344a; border-radius:9px; padding:9px 12px;
  text-align:center; overflow-wrap:anywhere; }}
</style></head><body>
<div class="chat">
  <div class="disclaimer">{html.escape(DISCLAIMER)}</div>
  <div class="meta">{html.escape(label)}</div>
  <div class="bubble">{_allowed_html(text)}</div>
  {f'<div class="keyboard">{rows}</div>' if rows else ''}
</div></body></html>"""


def main() -> int:
    cards = _card_data()
    report = {
        "renderer": "local Playwright chromium; not official Telegram client",
        "official_client": False,
        "disclaimer": DISCLAIMER,
        "checks": [],
        "cards": {},
        "screenshots": [],
    }
    browser = None
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/chromium", headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        for name, card in cards.items():
            text = str(card.get("text") or "")
            buttons = card.get("buttons") or []
            report["cards"][name] = {
                "label": card.get("label"),
                "text": text,
                "buttons": [str(b.get("text") or "") for b in buttons],
            }
            html_path = OUT / f"{name}.html"
            html_path.write_text(page_html(card.get("label") or name,
                                           text, buttons), encoding="utf-8")
            for width in (360, 1024):
                page = browser.new_page(
                    viewport={"width": width, "height": 900},
                    device_scale_factor=1)
                page.goto(html_path.as_uri(), wait_until="load")
                page.wait_for_timeout(200)
                overflow = page.evaluate("""() => ({
                  scrollWidth: document.documentElement.scrollWidth,
                  clientWidth: document.documentElement.clientWidth,
                  overflow: document.documentElement.scrollWidth >
                            document.documentElement.clientWidth + 1})""")
                has_disclaimer = page.evaluate(
                    """() => (document.body.innerText || '')
                        .includes('не официальным клиент Telegram') ||
                        (document.body.innerText || '')
                        .includes('Не официальный клиент Telegram')""")
                shot = OUT / f"{name}-{width}.png"
                page.screenshot(path=str(shot), full_page=True)
                page.close()
                report["screenshots"].append(str(shot.relative_to(ROOT)))
                report["checks"].append({
                    "name": f"{name}:overflow_{width}",
                    "expected": False,
                    "actual": bool(overflow["overflow"]),
                    "ok": not overflow["overflow"],
                })
                report["checks"].append({
                    "name": f"{name}:disclaimer_{width}",
                    "expected": True,
                    "actual": bool(has_disclaimer),
                    "ok": bool(has_disclaimer),
                })
            hits = sorted({m.group(0) for m in FORBIDDEN.finditer(
                text + "\n" + " ".join(str(b.get("text") or "")
                                       for b in buttons))})
            report["checks"].append({
                "name": f"{name}:internal_tokens",
                "expected": [],
                "actual": hits,
                "ok": not hits,
            })
        browser.close()
    failed = [c for c in report["checks"] if not c["ok"]]
    report["checks_total"] = len(report["checks"])
    report["checks_passed"] = len(report["checks"]) - len(failed)
    report["checks_failed"] = len(failed)
    report["verdict"] = "PASS" if not failed else "FAIL"
    (ROOT / "checks" / "visual_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": report["verdict"],
        "checks_total": report["checks_total"],
        "checks_passed": report["checks_passed"],
        "checks_failed": report["checks_failed"],
        "screenshots": report["screenshots"],
    }, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
