#!/usr/bin/env python3
"""Candidate-bound rendered smoke for the real shop/Mini App surface.

This is a *harness*, not acceptance: the executor must run it against the real
backend (real shop routers + real ShopPaymentService/intake/catalog/orders),
not against the stubbed ``render_shop.py`` fixtures.  It sets the same
``adminbot.initData``/``active_chat_id`` storage keys the real Mini App uses,
opens the page at desktop and mobile sizes, records console/page errors and
failed requests, and writes candidate-bound screenshots + a JSON summary.

Example:
  python evidence/epic-lp-final-release/harness/smoke_render.py \
    --base-url http://127.0.0.1:8831 \
    --init-data "$(python ...)" --chat-id -1005778012842 \
    --out /scratch/temp/visual-run-<sha>
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

CANDIDATE = "46d43fe97cf99bc7dc1908ffe6ff45b7016325fd"
TREE = "b9a56b07b3b56807ac082c49a78161bd29a53ff3"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--init-data", required=True)
    ap.add_argument("--chat-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chromium", default=os.environ.get(
        "CHROMIUM_BIN", "/usr/bin/chromium"))
    args = ap.parse_args()

    head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
    if head != CANDIDATE or tree != TREE:
        print("REFUSING: not the frozen candidate", file=sys.stderr)
        return 2

    from playwright.sync_api import sync_playwright

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    console: list[dict] = []
    page_errors: list[str] = []
    failed: list[dict] = []
    shots: list[str] = []

    boot = """
      try { sessionStorage.setItem('adminbot.initData', %s); } catch (e) {}
      try { localStorage.setItem('adminbot.active_chat_id', %s); } catch (e) {}
    """ % (json.dumps(args.init_data), json.dumps(str(args.chat_id)))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.chromium)
        for label, width, height in (
                ("desktop-1280", 1280, 900), ("mobile-390", 390, 844)):
            context = browser.new_context(viewport={"width": width,
                                                    "height": height})
            page = context.new_page()
            page.add_init_script(boot)
            page.on("console", lambda msg: console.append(
                {"type": msg.type, "text": msg.text}))
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            page.on("requestfailed", lambda req: failed.append(
                {"url": req.url, "failure": str(req.failure)}))
            page.goto(args.base_url, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(1500)
            shot = out / f"{label}-storefront.png"
            page.screenshot(path=str(shot), full_page=True)
            shots.append(str(shot))
            context.close()
        browser.close()

    summary = {
        "candidate": head,
        "tree": tree,
        "base_url": args.base_url,
        "chat_id": args.chat_id,
        "shots": shots,
        "console": console,
        "page_errors": page_errors,
        "failed_requests": failed,
        "note": "Smoke only. The executor must extend this to the "
                "owner-free/personality/agentic/media/timers matrix and bind "
                "each assertion to real order/DB state.",
    }
    (out / "run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"shots": shots, "page_errors": page_errors,
                      "failed": len(failed)}, ensure_ascii=False))
    return 1 if page_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
