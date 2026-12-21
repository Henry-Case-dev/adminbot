#!/usr/bin/env python3
"""Verify a stalled stylesheet request does not hold app-ready to the 12 s watchdog."""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
import time
from datetime import datetime, timezone

from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EVIDENCE = HERE.parents[1]
ROOT_DEFAULT = HERE.parents[5]
sys.path.insert(0, str(SCRIPTS))
import probe_perf as pp  # noqa: E402


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = pathlib.Path(args.out) if args.out else (
        EVIDENCE / "raw" / f"css_hang_{args.label}.json")
    port = pp.free_port()
    proc = pp.subprocess.Popen(
        [sys.executable, str(SCRIPTS / "fixture_server.py"),
         "--root", str(pathlib.Path(args.root).resolve()), "--port", str(port)],
        stdout=pp.subprocess.DEVNULL, stderr=pp.subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    try:
        if not pp.wait_port(base, 15):
            raise SystemExit("fixture did not start")
        release = asyncio.Event()
        stalled = []
        async with async_playwright() as pw:
            b = await pw.chromium.launch(headless=True,
                                         executable_path="/usr/bin/chromium",
                                         args=pp.ARGS)
            try:
                ctx = await b.new_context(
                    viewport={"width": 390, "height": 844},
                    device_scale_factor=2, is_mobile=True, has_touch=True,
                    locale="ru-RU", timezone_id="Europe/Moscow")
                await ctx.add_init_script(pp.INIT_SCRIPT)
                await ctx.add_cookies([{"name": "fixture_role", "value": "global",
                                        "url": base.split("/web")[0]}])
                page = await ctx.new_page()

                async def stall(route):
                    stalled.append(route.request.url)
                    try:
                        await release.wait()
                    except Exception:
                        pass
                    try:
                        await route.abort()
                    except Exception:
                        pass

                await page.route("**/*.css*", stall)
                t0 = time.perf_counter()
                await page.goto(base + "?fixture_role=global#/status",
                                wait_until="commit", timeout=30000)
                try:
                    await page.wait_for_function(
                        "() => document.body && document.body.classList.contains('app-ready')",
                        timeout=15000)
                except Exception:
                    pass
                app_ready_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                await page.wait_for_function(
                    """() => { const s=document.querySelector('[data-summary-state]');
                      const v=s&&s.querySelector('.nc-kpi__value');
                      return !!(s && s.getAttribute('data-summary-state') !== 'loading'
                        && v && String(v.textContent||'').trim() !== '—'); }""",
                    timeout=12000)
                state = await page.evaluate(r"""() => {
                  const P = window.__r05 || {marks:{}};
                  const s = document.querySelector('[data-summary-state]');
                  const links = Array.from(document.querySelectorAll('link[data-boot-style]'));
                  return {
                    appReady: !!(document.body && document.body.classList.contains('app-ready')),
                    appReadyMark: P.marks && P.marks.appReady != null ? P.marks.appReady : null,
                    summaryState: s ? s.getAttribute('data-summary-state') : null,
                    stylesSettled: !!window.__adminbotBootStylesSettled,
                    stylesReadyResolved: !!window.__adminbotBootStylesSettled,
                    styleLinks: links.map(l => ({disabled: l.disabled,
                                                media: l.getAttribute('media'),
                                                hasSheet: !!l.sheet})),
                    watchdog: window.__adminbotBootWatchdog || null,
                    errors: (P.errors || []),
                  };
                }""")
                shot = EVIDENCE / "shots" / f"css_hang_{args.label}.jpg"
                try:
                    await page.screenshot(path=str(shot), type="jpeg", quality=70)
                except Exception:
                    pass
                release.set()
                await page.wait_for_timeout(200)
                await ctx.close()
            finally:
                await b.close()
        res = {
            "label": args.label,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "stalled_css_requests": stalled,
            "app_ready_wall_ms": app_ready_wall_ms,
            "state": state,
            "watchdog_ms": 12000,
            "fallback_ms": 4000,
            "passed": bool(state.get("appReady")
                           and state.get("appReadyMark") is not None
                           and state.get("appReadyMark") < 12000
                           and state.get("summaryState") != "loading"),
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(main())
