#!/usr/bin/env python3
"""Playwright rendered checks for candidate-bound tier-priced avatar cards."""
from __future__ import annotations

import functools
import http.server
import json
import re
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1]
PANEL = OUT / "panel"
HTML = PANEL / "html"
PNG = PANEL / "png"
JSON = PANEL / "json"
WIDTHS = ((360, 1024),)
FORBIDDEN = [
    "fingerprint", "capability", "target_user_id", "target_username",
    "target_label", "callback_data", "session_id", "order_id", "vote_id",
    "payload", "shopmod:", "sp:c", "sp:x", "sp:bk", "sp:e", "sp:start",
    "sp:home", "sp:mine", "sp:close", "max_runs", "starts_at", "expires_at",
    "authorized_unpaid", "awaiting_payment", "admin_bypass", "NULL", "None",
    "json",
]
HEX_ID = re.compile(r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)


def norm(value: str) -> str:
    return str(value or "").replace("⭐", "★")


def serve(directory: Path):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


DOM_JS = r"""
() => {
  const vw = innerWidth;
  const doc = document.documentElement;
  const body = document.body;
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height}; };
  const rgba = (value) => { const m = String(value||'').match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(',').map(parseFloat); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lum = (c) => { const f=(v)=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)}; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const bgOf = (el) => { let n=el; while(n){ const c=rgba(getComputedStyle(n).backgroundColor); if(c&&c.a>0.99) return c; n=n.parentElement;} return {r:14,g:22,b:33,a:1}; };
  const contrast = (a,b) => { const l1=lum(a),l2=lum(b); return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05); };
  const visible = (el) => { const s=getComputedStyle(el), r=el.getBoundingClientRect(); return s.display!=='none'&&s.visibility!=='hidden'&&parseFloat(s.opacity||'1')>0&&r.width>0&&r.height>0; };
  const textOf = (el) => (el.innerText||'').trim();
  const bubbles = [...document.querySelectorAll('.bubble')].map((el)=>{ const r=rectOf(el), cs=getComputedStyle(el); return {cls:el.className,...r,visible:visible(el),overflow:el.scrollWidth>el.clientWidth+1,fontSize:parseFloat(cs.fontSize)}; });
  const buttons = [...document.querySelectorAll('button')].map((el)=>{ const r=rectOf(el), cs=getComputedStyle(el); return {tag:el.tagName,type:el.getAttribute('type'),text:textOf(el),action:el.getAttribute('data-action'),callback:el.getAttribute('data-callback'),disabled:!!el.disabled,...r,visible:visible(el),clipped:el.scrollWidth>el.clientWidth+1||el.scrollHeight>el.clientHeight+1,fontSize:parseFloat(cs.fontSize),contrast:Number(contrast(rgba(cs.color),bgOf(el)).toFixed(2))}; });
  const overflowNodes = [...document.querySelectorAll('body *')].filter((el)=>visible(el)&&!['SCRIPT','STYLE'].includes(el.tagName)).map((el)=>({el,r:rectOf(el)})).filter(({r})=>r.right>vw+0.5||r.left<-0.5).map(({el,r})=>({tag:el.tagName,cls:String(el.className||''),text:textOf(el).slice(0,60),...r}));
  const bubbleBody = document.querySelector('.bubble-body');
  const textColor = rgba(bubbleBody?getComputedStyle(bubbleBody).color:'#e9eef5');
  const textBg = bubbleBody?bgOf(bubbleBody):{r:24,g:37,b:51,a:1};
  const note = document.querySelector('.evidence-note');
  const noteColor = note?rgba(getComputedStyle(note).color):null;
  const noteBg = note?bgOf(note):null;
  return {vw,docScrollWidth:doc.scrollWidth,clientWidth:doc.clientWidth,bodyScrollWidth:body.scrollWidth,overflow:doc.scrollWidth>doc.clientWidth,bodyOverflow:body.scrollWidth>body.clientWidth,bubbles,buttons,overflowNodes,contrast:Number(contrast(textColor,textBg).toFixed(2)),noteContrast:note?Number(contrast(noteColor,noteBg).toFixed(2)):null,visibleText:body.innerText,buttonText:buttons.map((b)=>b.text),bodyData:{card:body.getAttribute('data-card'),scenario:body.getAttribute('data-scenario'),stage:body.getAttribute('data-stage'),candidate:body.getAttribute('data-candidate')}};
}
"""


def main() -> int:
    cards = json.loads((PANEL / "cards.json").read_text(encoding="utf-8"))
    PNG.mkdir(parents=True, exist_ok=True)
    server, _thread = serve(HTML)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    summary = {
        "engine": "Playwright Chromium",
        "candidate": cards["candidate"],
        "base_url": base,
        "checks": [],
        "screenshots": [],
        "failures": [],
    }
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                executable_path="/usr/bin/chromium",
                args=["--no-sandbox", "--disable-dev-shm-usage"])
            summary["chromium_version"] = browser.version
            for card in cards["cards"]:
                for width, height in WIDTHS:
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1, color_scheme="dark",
                        locale="ru-RU")
                    result = {"card": card["id"], "width": width,
                              "height": height, "failures": []}
                    try:
                        page.goto(f"{base}/{card['id']}.html",
                                  wait_until="load", timeout=60000)
                        page.wait_for_timeout(120)
                        dom = page.evaluate(DOM_JS)
                        visible = norm(dom["visibleText"])
                        forbidden_hits = [
                            token for token in FORBIDDEN
                            if re.search(r"(?<![\w])" + re.escape(token)
                                         + r"(?![\w])", visible, re.I)]
                        if "{" in visible or "}" in visible:
                            forbidden_hits.append("json-brace")
                        hex_hits = HEX_ID.findall(visible)
                        missing = [want for want in card.get("expected_contains", [])
                                   if norm(want) not in visible]
                        actual_labels = [norm(x) for x in dom["buttonText"]]
                        expected_norm = [norm(x) for x in card["expected_buttons"]]
                        checks = {
                            "viewport": dom["vw"] == width,
                            "candidate_match": (
                                dom["bodyData"]["card"] == card["id"]
                                and dom["bodyData"]["candidate"]
                                == cards["candidate"]),
                            "not_official_client_label_visible": (
                                "не официальный клиент Telegram" in visible
                                and "Локальная реконструкция" in visible),
                            "no_document_overflow": not dom["overflow"],
                            "no_body_overflow": not dom["bodyOverflow"],
                            "no_overflow_nodes": len(dom["overflowNodes"]) == 0,
                            "bubbles_visible": all(b["visible"]
                                                   for b in dom["bubbles"]),
                            "bubbles_no_internal_overflow": all(
                                not b["overflow"] for b in dom["bubbles"]),
                            "buttons_are_real": all(
                                b["tag"] == "BUTTON"
                                and b["type"] == "button"
                                and not b["disabled"] and b["visible"]
                                for b in dom["buttons"]),
                            "buttons_not_clipped": all(
                                not b["clipped"] for b in dom["buttons"]),
                            "buttons_match_expected": (
                                actual_labels == expected_norm),
                            "no_internal_tokens": not forbidden_hits,
                            "no_service_hex_ids": not hex_hits,
                            "expected_text_present": not missing,
                            "text_contrast>=4.5": dom["contrast"] >= 4.5,
                            "note_contrast>=4.5": (
                                dom["noteContrast"] is None
                                or dom["noteContrast"] >= 4.5),
                            "button_contrast>=4.5": all(
                                b["contrast"] >= 4.5
                                for b in dom["buttons"]),
                            "font_size>=14": (
                                all(b["fontSize"] >= 14
                                    for b in dom["bubbles"])
                                and all(b["fontSize"] >= 14
                                        for b in dom["buttons"])),
                        }
                        shot = PNG / f"{card['id']}-{width}.png"
                        page.screenshot(path=str(shot), full_page=True)
                        page.evaluate("() => { window.__clicks = []; }")
                        page.evaluate(
                            "() => document.querySelectorAll("
                            "'button[data-action]').forEach(b=>b.click())")
                        clicks = page.evaluate("() => window.__clicks")
                        checks["clicks_delivered"] = (
                            [c["label"] for c in clicks] == actual_labels)
                        result.update({
                            "checks": checks,
                            "screenshot": str(shot.relative_to(OUT)),
                            "dom": {
                                "vw": dom["vw"],
                                "docScrollWidth": dom["docScrollWidth"],
                                "clientWidth": dom["clientWidth"],
                                "bodyScrollWidth": dom["bodyScrollWidth"],
                                "overflowNodes": dom["overflowNodes"],
                                "bubbles": dom["bubbles"],
                                "buttons": dom["buttons"],
                                "contrast": dom["contrast"],
                                "noteContrast": dom["noteContrast"],
                                "visibleText": visible,
                                "forbidden_hits": forbidden_hits,
                                "service_hex_ids": hex_hits,
                                "missing_expected_text": missing,
                                "clicks": clicks,
                                "bodyData": dom["bodyData"],
                            },
                        })
                        result["failures"] = [
                            key for key, ok in checks.items() if not ok]
                        json_path = JSON / f"render-{card['id']}-{width}.json"
                    except Exception as exc:  # noqa: BLE001
                        result["failures"] = ["exception"]
                        result["error"] = f"{type(exc).__name__}: {exc}"
                        json_path = JSON / f"render-{card['id']}-{width}.json"
                    finally:
                        page.close()
                    json_path.write_text(
                        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
                    summary["checks"].append({
                        "card": card["id"],
                        "width": width,
                        "height": height,
                        "pass": not result["failures"],
                        "failures": result["failures"],
                        "screenshot": result.get("screenshot"),
                    })
                    if result.get("screenshot"):
                        summary["screenshots"].append(result["screenshot"])
                    if result["failures"]:
                        summary["failures"].append({
                            "card": card["id"], "width": width,
                            "failures": result["failures"]})
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    summary["counts"] = {
        "cards": len(cards["cards"]),
        "widths": len(WIDTHS),
        "scenarios": len(summary["checks"]),
        "passed": sum(1 for c in summary["checks"] if c["pass"]),
        "failed": len(summary["failures"]),
        "screenshots": len(summary["screenshots"]),
    }
    summary["verdict"] = "PASS" if not summary["failures"] else "FAIL"
    (PANEL / "render-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2)[:4000])
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
