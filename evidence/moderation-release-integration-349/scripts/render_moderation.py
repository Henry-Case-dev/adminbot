#!/usr/bin/env python3
"""Playwright Chromium checks for the exact-candidate moderation cards."""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import re
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1]
EVIDENCE = OUT / "moderation"
REPO = OUT
HTML = EVIDENCE / "html"
PW = EVIDENCE / "pw"
WIDTHS = (360, 1024)
FORBIDDEN = [
    "fingerprint", "capability", "target_user_id", "target_username",
    "target_label", "media_restrict", "media_allow", "until_date",
    "stars_paid", "refund_pending", "callback_data", "session_id",
    "order_id", "vote_id", "payload", "shopmod:", "sp:ic", "sp:ie",
    "sp:ix", "sp:st", "sp:mine", "sp:close", "NULL", "None",
]
HEX_ID = re.compile(r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
USER_ID = re.compile(r"\(\#\d+\)")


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
  const rectOf = (el) => {
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            width: r.width, height: r.height};
  };
  const rgba = (value) => {
    const m = String(value || '').match(
      /rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x));
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  };
  const lum = (c) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const bgOf = (el) => {
    let node = el;
    while (node) {
      const c = rgba(getComputedStyle(node).backgroundColor);
      if (c && c.a > 0.99) return c;
      node = node.parentElement;
    }
    return {r: 14, g: 22, b: 33, a: 1};
  };
  const contrast = (a, b) => {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const visible = (el) => {
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return s.display !== 'none' && s.visibility !== 'hidden'
      && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
  };
  const textOf = (el) => (el.innerText || '').trim();
  const bubbles = [...document.querySelectorAll('.bubble,.poll')].map((el) => {
    const r = rectOf(el);
    const cs = getComputedStyle(el);
    return {cls: el.className, ...r, visible: visible(el),
            overflow: el.scrollWidth > el.clientWidth + 1,
            fontSize: parseFloat(cs.fontSize)};
  });
  const buttons = [...document.querySelectorAll('button')].map((el) => {
    const r = rectOf(el);
    const cs = getComputedStyle(el);
    return {
      tag: el.tagName, type: el.getAttribute('type'),
      text: textOf(el), action: el.getAttribute('data-action'),
      callback: el.getAttribute('data-callback'),
      poll_option: el.getAttribute('data-poll-option'),
      disabled: !!el.disabled, ...r,
      visible: visible(el),
      clipped: el.scrollWidth > el.clientWidth + 1
        || el.scrollHeight > el.clientHeight + 1,
      fontSize: parseFloat(cs.fontSize),
      contrast: Number(contrast(rgba(cs.color), bgOf(el)).toFixed(2)),
    };
  });
  const overflowNodes = [...document.querySelectorAll('body *')]
    .filter((el) => visible(el) && !['SCRIPT','STYLE'].includes(el.tagName))
    .map((el) => ({el, r: rectOf(el)}))
    .filter(({r}) => r.right > vw + 0.5 || r.left < -0.5)
    .map(({el, r}) => ({tag: el.tagName, cls: String(el.className || ''),
                        text: textOf(el).slice(0, 60), ...r}));
  const textNodes = [...document.querySelectorAll('.bubble-body,.poll-question,'
    + '.poll-label,.poll-footer,.inline-btn')].map((el) => {
    const cs = getComputedStyle(el);
    return {text: textOf(el).slice(0, 80), fontSize: parseFloat(cs.fontSize),
            clipped: el.scrollWidth > el.clientWidth + 1
              || el.scrollHeight > el.clientHeight + 1};
  });
  const example = document.querySelector('.bubble-body,.poll-question,button');
  const textColor = rgba(example ? getComputedStyle(example).color : '#e9eef5');
  const textBg = example ? bgOf(example) : {r: 24, g: 37, b: 51, a: 1};
  return {
    vw, docScrollWidth: doc.scrollWidth, clientWidth: doc.clientWidth,
    bodyScrollWidth: body.scrollWidth,
    overflow: doc.scrollWidth > doc.clientWidth,
    bodyOverflow: body.scrollWidth > doc.clientWidth,
    bubbles, buttons, overflowNodes, textNodes,
    contrast: Number(contrast(textColor, textBg).toFixed(2)),
    visibleText: body.innerText,
    buttonText: buttons.map((b) => b.text),
    bodyData: {card: body.getAttribute('data-card'),
               candidate: body.getAttribute('data-candidate'),
               version: body.getAttribute('data-version')},
  };
}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--headful", action="store_true")
    args = parser.parse_args()
    PW.mkdir(parents=True, exist_ok=True)
    (OUT / "checks").mkdir(parents=True, exist_ok=True)
    cards = json.loads((EVIDENCE / "cards.json").read_text("utf-8"))
    server, thread = serve(HTML)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    p2_poll_seconds = int(cards["independent_expectations"]["p2_poll_seconds"])
    if p2_poll_seconds % 60 == 0:
        p2_poll_footer = f"Открытое голосование, {p2_poll_seconds // 60} мин"
    else:
        p2_poll_footer = f"Открытое голосование, {p2_poll_seconds} сек"
    summary = {
        "engine": "Playwright Chromium",
        "candidate": cards["candidate"],
        "version": cards["version"],
        "base_url": base,
        "widths": list(WIDTHS),
        "checks": [],
        "screenshots": [],
        "failures": [],
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=not args.headful,
                args=["--no-sandbox", "--disable-dev-shm-usage"])
            summary["chromium_version"] = browser.version
            summary["chromium_executable"] = p.chromium.executable_path
            for card in cards["cards"]:
                expected_buttons = card.get("expected_buttons") or []
                expected_labels = []
                expected_actions = []
                for msg in card["messages"]:
                    if msg["kind"] == "poll":
                        for i, label in enumerate(msg["options"]):
                            expected_labels.append(label)
                            expected_actions.append(f"poll-{i}")
                    for btn in msg.get("buttons", []):
                        expected_labels.append(btn["text"])
                        expected_actions.append(btn.get("action"))
                for width in WIDTHS:
                    page = browser.new_page(
                        viewport={"width": width, "height": 1024},
                        device_scale_factor=1, color_scheme="dark",
                        locale="ru-RU")
                    result = {"card": card["id"], "width": width,
                              "failures": []}
                    try:
                        page.goto(f"{base}/{card['id']}.html",
                                  wait_until="load")
                        page.wait_for_timeout(150)
                        dom = page.evaluate(DOM_JS)
                        visible_norm = norm(dom["visibleText"])
                        forbidden_hits = [
                            token for token in FORBIDDEN
                            if re.search(r"(?<![\w])" + re.escape(token)
                                         + r"(?![\w])", visible_norm,
                                         re.I)]
                        if "{" in visible_norm or "}" in visible_norm:
                            forbidden_hits.append("json-brace")
                        hex_hits = HEX_ID.findall(visible_norm)
                        user_hits = USER_ID.findall(visible_norm)
                        missing = [
                            want for want in card.get("expected_contains", [])
                            if norm(want) not in visible_norm]
                        actual_buttons_norm = [norm(x) for x in
                                               dom["buttonText"]]
                        expected_buttons_norm = [norm(x) for x in
                                                 expected_labels]
                        checks = {
                            "viewport": dom["vw"] == width,
                            "candidate_version_match": dom["bodyData"] == {
                                "card": card["id"],
                                "candidate": cards["candidate"],
                                "version": cards["version"]},
                            "poll_timer_p2_fact": (
                                True if card.get("stage") != "confirm"
                                else p2_poll_footer in visible_norm
                                and "10 мин" not in visible_norm),
                            "no_document_overflow": not dom["overflow"],
                            "no_body_overflow": not dom["bodyOverflow"],
                            "no_overflow_nodes": len(dom["overflowNodes"]) == 0,
                            "bubbles_visible": all(b["visible"] for b in
                                                   dom["bubbles"]),
                            "bubbles_no_internal_overflow": all(
                                not b["overflow"] for b in dom["bubbles"]),
                            "buttons_are_real": all(
                                b["tag"] == "BUTTON" and b["type"] == "button"
                                and not b["disabled"] and b["visible"]
                                for b in dom["buttons"]),
                            "buttons_not_clipped": all(
                                not b["clipped"] for b in dom["buttons"]),
                            "buttons_match_expected": (
                                actual_buttons_norm == expected_buttons_norm),
                            "button_actions_match": (
                                [b["action"] for b in dom["buttons"]]
                                == expected_actions),
                            "no_internal_tokens": not forbidden_hits,
                            "no_service_hex_ids": not hex_hits,
                            "expected_text_present": not missing,
                            "text_contrast>=4.5": dom["contrast"] >= 4.5,
                            "button_contrast>=4.5": all(
                                b["contrast"] >= 4.5 for b in dom["buttons"]),
                            "font_size>=14": all(
                                b["fontSize"] >= 14 for b in dom["bubbles"])
                                and all(b["fontSize"] >= 14 for b in
                                        dom["buttons"]),
                        }
                        # Default-state screenshot before exercising controls.
                        shot = PW / f"{card['id']}-{width}.png"
                        page.screenshot(path=str(shot), full_page=True)
                        result["screenshot"] = str(shot.relative_to(OUT))
                        summary["screenshots"].append(
                            str(shot.relative_to(OUT)))
                        # Click every rendered control and verify the listener
                        # recorded the same real action set.
                        page.evaluate("window.__clicks = []")
                        page.evaluate(
                            "document.querySelectorAll('button[data-action]')"
                            ".forEach((b) => b.click())")
                        clicks = page.evaluate("window.__clicks")
                        checks["clicks_delivered"] = (
                            [c["action"] for c in clicks] == expected_actions)
                        checks["click_labels_match"] = (
                            [norm(c["label"]) for c in clicks]
                            == actual_buttons_norm)
                        for key, ok in checks.items():
                            if not ok:
                                result["failures"].append(key)
                        result.update({
                            "poll_seconds_expected": (
                                p2_poll_seconds
                                if card.get("stage") == "confirm" else None),
                            "checks": checks,
                            "dom": {
                                "docScrollWidth": dom["docScrollWidth"],
                                "clientWidth": dom["clientWidth"],
                                "bodyScrollWidth": dom["bodyScrollWidth"],
                                "overflowNodes": dom["overflowNodes"],
                                "bubbles": dom["bubbles"],
                                "buttons": dom["buttons"],
                                "contrast": dom["contrast"],
                                "visibleText": visible_norm,
                                "forbidden_hits": forbidden_hits,
                                "service_hex_ids": hex_hits,
                                "telegram_user_id_labels": user_hits,
                                "missing_expected_text": missing,
                                "clicks": clicks,
                                "bodyData": dom["bodyData"],
                            },
                        })
                    except Exception as exc:      # noqa: BLE001
                        result["failures"].append(
                            f"exception:{type(exc).__name__}")
                        result["error"] = str(exc)[:500]
                    finally:
                        page.close()
                    (PW / f"{card['id']}-{width}.json").write_text(
                        json.dumps(result, ensure_ascii=False, indent=2)
                        + "\n", encoding="utf-8")
                    summary["checks"].append({
                        "card": card["id"], "width": width,
                        "pass": not result["failures"],
                        "failures": result["failures"],
                        "screenshot": result.get("screenshot"),
                    })
                    if result["failures"]:
                        summary["failures"].append(
                            {"card": card["id"], "width": width,
                             "failures": result["failures"]})
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    summary["counts"] = {
        "cards": len(cards["cards"]),
        "widths": len(WIDTHS),
        "checks": len(summary["checks"]),
        "passed": sum(1 for c in summary["checks"] if c["pass"]),
        "failed": len(summary["failures"]),
        "screenshots": len(summary["screenshots"]),
    }
    summary["verdict"] = "PASS" if not summary["failures"] else "FAIL"
    (PW / "checks.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (OUT / "checks/moderation-pw.json").write_text(
        json.dumps({"verdict": summary["verdict"],
                    "counts": summary["counts"],
                    "chromium_version": summary.get("chromium_version"),
                    "failures": summary["failures"]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": summary["verdict"],
                      "counts": summary["counts"],
                      "chromium_version": summary.get("chromium_version")},
                     ensure_ascii=False))
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
