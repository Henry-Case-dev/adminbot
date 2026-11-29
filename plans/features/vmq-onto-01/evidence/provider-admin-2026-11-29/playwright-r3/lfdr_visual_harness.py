"""Focused VMQ LfDR visual evidence using the canonical QRNG static harness.

The imported harness serves the candidate's real ``web/`` tree, including the
versioned ``/static`` dependency paths.  Playwright intercepts only the
read-only test API so both deterministic result states can be rendered.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = HERE
while REPO != os.path.dirname(REPO) and not os.path.isfile(os.path.join(REPO, "web", "index.html")):
    REPO = os.path.dirname(REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import ui_qrng_ux0810_e2e as canonical  # noqa: E402

OUT = HERE
URL = canonical.BASE + "/web/index.html#/modules/random"


def run_case(browser, width, height, name, payload):
    errors = []
    console_errors = []
    requests = []
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(canonical.TMA_STUB)

    def route_handler(route):
        if route.request.url.split("?")[0].endswith("/api/random/test"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload, ensure_ascii=False))
        else:
            route.continue_()

    context.route("**/api/**", route_handler)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: console_errors.append(msg.text)
            if msg.type == "error" else None)
    page.on("request", lambda request: requests.append(request.url)
            if "/api/" in request.url else None)
    page.goto(URL, wait_until="load")
    page.wait_for_selector("[data-random-summary]", timeout=20000)
    details = page.locator("[data-random-provider-details]")
    if not details.get_attribute("open"):
        details.locator(":scope > summary").click()
    button = page.locator("[data-random-check-lfdr]")
    button.scroll_into_view_if_needed()
    button.click()
    result = page.locator("[data-random-check-lfdr-result]")
    result.wait_for(state="visible", timeout=10000)
    text = result.inner_text()
    shot = os.path.join(OUT, "%s-%sx%s.png" % (name, width, height))
    page.screenshot(path=shot, full_page=True)
    record = {
        "case": name, "viewport": [width, height], "url": page.url,
        "result_text": text, "result_visible": result.is_visible(),
        "lfdr_card_visible": page.locator('[data-random-provider="lfdr"]').is_visible(),
        "horizontal_overflow": page.evaluate(
            "document.documentElement.scrollWidth > window.innerWidth + 1"),
        "page_errors": errors, "console_errors": console_errors,
        "api_requests": [u.split("?")[0] for u in requests], "screenshot": shot,
    }
    context.close()
    return record


def main():
    server = canonical._start_server()
    records = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for width, height in ((1440, 900), (390, 844)):
                records.append(run_case(browser, width, height, "lfdr-success", {
                    "provider": "lfdr", "healthy": True, "status": "healthy",
                    "latency_ms": 12, "checked_at": 1794909600,
                }))
                records.append(run_case(browser, width, height, "lfdr-error", {
                    "provider": "lfdr", "healthy": False, "status": "unavailable",
                    "reason": "retry later", "blocker": "rate_limit",
                    "latency_ms": 31, "checked_at": 1794909601,
                }))
            browser.close()
    finally:
        server.shutdown()
    report = {"url": URL, "server": "canonical ui_qrng_ux0810_e2e Handler",
              "static_root": "candidate/web (including candidate/web/static)",
              "cases": records,
              "ok": all(not r["page_errors"] and not r["console_errors"]
                         and not r["horizontal_overflow"]
                         and r["result_visible"] and r["lfdr_card_visible"]
                         for r in records)}
    path = os.path.join(OUT, "lfdr-visual-report.json")
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
