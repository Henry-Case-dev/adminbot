#!/usr/bin/env python3
"""R04-04 rendered probe: settings → Случайность (loopback fixture, no prod).

Captures the real candidate/baseline web/ files at 320..1600 CSS px with the
same production-like example combo fixture values (never hardcoded in UI).
Run from repo root:
  python plans/features/r04-04/evidence/scripts/probe_random.py \
      --root <checkout> --label after --out evidence/raw/rendered_after.json
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
REPO = HERE.parents[5]
EV = REPO / "plans/features/r04-04/evidence"
WIDTHS = [320, 360, 390, 412, 768, 1024, 1366, 1440, 1600]
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]


def wait_port(url, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return True
        except Exception:
            time.sleep(0.15)
    return False


def metrics(page):
    return page.evaluate("""() => {
      const q = (s) => document.querySelector(s);
      const qa = (s) => Array.from(document.querySelectorAll(s));
      const box = (el) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y),
                w: Math.round(r.width), h: Math.round(r.height),
                sw: el.scrollWidth, cw: el.clientWidth,
                clippedX: el.scrollWidth > el.clientWidth + 1};
      };
      const main = q('main.scroll-area');
      const summary = q('[data-random-summary]');
      const rows = qa('[data-random-provider-summary]').map((el) => ({
        id: el.getAttribute('data-random-provider-summary'),
        box: box(el),
        name: box(el.querySelector('.random-provider-row__name')),
        state: box(el.querySelector('.random-provider-row__state')),
        reserve: box(el.querySelector('.random-provider-row__reserve')),
        text: (el.innerText || '').replace(/\\s+/g, ' ').trim(),
      }));
      const lines = qa('[data-random-summary-line]').map((el) => ({
        n: el.getAttribute('data-random-summary-line'),
        text: (el.innerText || '').trim(),
        box: box(el),
      }));
      const keys = q('[data-random-provider-details]');
      const diag = q('[data-random-diagnostics]');
      const lfdrBtn = q('[data-random-check-lfdr]');
      const warn = q('[data-random-fallback-empty-warning]');
      const preview = q('[data-random-chain-preview]');
      return {
        viewport: {w: window.innerWidth, h: window.innerHeight,
                   dpr: window.devicePixelRatio},
        doc: {sw: document.documentElement.scrollWidth,
              cw: document.documentElement.clientWidth},
        main: main ? {sw: main.scrollWidth, cw: main.clientWidth} : null,
        appReady: !!document.body.classList.contains('app-ready'),
        summaryBox: box(summary),
        summaryLines: lines,
        providerRows: rows,
        providerRowsOverflow: rows.filter((r) => r.box && r.box.clippedX).map((r) => r.id),
        keysOpen: !!(keys && keys.open),
        diagnosticsOpen: !!(diag && diag.open),
        keysPresent: !!keys,
        diagPresent: !!diag,
        lfdrButton: lfdrBtn ? {disabled: lfdrBtn.disabled,
                               text: (lfdrBtn.innerText || '').trim(),
                               visible: lfdrBtn.getBoundingClientRect().width > 0} : null,
        warning: warn ? (warn.innerText || '').trim() : '',
        preview: preview ? (preview.innerText || '').trim() : '',
        bodyText: (summary ? summary.innerText : '').replace(/\\s+/g, ' ').trim().slice(0, 1200),
        actionButtons: qa('[data-random-summary-actions] button').map((b) => ({
          text: (b.innerText || '').trim(), disabled: b.disabled,
          box: box(b),
        })),
      };
    }""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--port", type=int, default=9494)
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots-dir", default=None)
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else EV / "raw" / f"rendered_{args.label}.json"
    shots = pathlib.Path(args.shots_dir) if args.shots_dir else (EV / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    def _git(args_):
        try:
            return subprocess.check_output(["git"] + args_, cwd=str(root),
                                           text=True,
                                           stderr=subprocess.DEVNULL).strip()
        except Exception:
            return ""
    git_commit = _git(["rev-parse", "HEAD"])
    git_status = _git(["status", "--short"]).splitlines() if git_commit else []
    git_branch = _git(["branch", "--show-current"]) if git_commit else ""
    log = open("/tmp/opencode/r04_fixture.log", "w")
    srv = subprocess.Popen(
        [sys.executable, str(EV / "scripts/fixture_server.py"),
         "--port", str(args.port), "--root", str(root)],
        stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{args.port}/web/"
    if not wait_port(f"http://127.0.0.1:{args.port}/__fixture/boot.js"):
        srv.terminate()
        raise SystemExit("fixture server did not start")
    report = {
        "label": args.label,
        "root": str(root),
        "git_commit": git_commit or "base-archive-382df005505f8198b5255a1c8a0d6b2a32d0d422",
        "git_branch": git_branch or "(base archive)",
        "worktree_status": git_status,
        "fixture": "production-like example combo (IBM invalid_instance, explicit empty reserve, local fallback)",
        "widths": {},
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                        args=ARGS)
            for w in WIDTHS:
                h = 900 if w >= 768 else 844
                ctx = browser.new_context(
                    viewport={"width": w, "height": h},
                    is_mobile=(w < 600), has_touch=(w < 600))
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(base + "?fixture_role=global#/modules/random/settings",
                          wait_until="domcontentloaded")
                try:
                    page.wait_for_function(
                        "() => document.body && document.body.classList.contains('app-ready')",
                        timeout=25000)
                except Exception as exc:
                    errors.append("app-ready timeout: " + str(exc))
                page.wait_for_timeout(700)
                # Ensure settings workspace tab is selected if route fell back.
                if not page.locator("[data-random-summary]").count():
                    try:
                        page.locator('[data-workspace-tab="settings"]').first.click()
                        page.wait_for_timeout(500)
                    except Exception as exc:
                        errors.append("settings click: " + str(exc))
                meas = metrics(page)
                meas["errors"] = errors
                # Screenshot main page (full viewport) and summary card.
                page.screenshot(path=str(shots / f"{args.label}_random_{w}.jpg"),
                                type="jpeg", quality=78)
                if page.locator("[data-random-summary]").count():
                    page.locator("[data-random-summary]").screenshot(
                        path=str(shots / f"{args.label}_random_summary_{w}.jpg"),
                        type="jpeg", quality=80)
                # At narrow/wide representative sizes also open key cards/diagnostics.
                if w in (390, 1440):
                    try:
                        page.locator("[data-random-provider-details] > summary").first.click()
                        page.wait_for_timeout(250)
                        page.locator("[data-random-provider-details]").scroll_into_view_if_needed()
                        page.screenshot(path=str(shots / f"{args.label}_random_keys_{w}.jpg"),
                                        type="jpeg", quality=78)
                        meas["keysOpened"] = metrics(page)
                        meas["keysOpened"]["lfdrButton"] = page.evaluate("""() => { const b=document.querySelector('[data-random-check-lfdr]'); return b ? {disabled:b.disabled, text:(b.innerText||'').trim(), visible:b.getBoundingClientRect().width>0} : null; }""")
                        page.locator("[data-random-diagnostics] > summary").first.click()
                        page.wait_for_timeout(250)
                        page.locator("[data-random-diagnostics]").scroll_into_view_if_needed()
                        page.screenshot(path=str(shots / f"{args.label}_random_diag_{w}.jpg"),
                                        type="jpeg", quality=78)
                    except Exception as exc:
                        errors.append("details: " + str(exc))
                # Draft preview / reset interaction at 390 (after only if controls exist).
                if w == 390 and page.locator("[data-random-action-configure]").count():
                    try:
                        page.locator("[data-random-action-configure]").click()
                        page.wait_for_timeout(250)
                        meas["draftPreview"] = page.evaluate(
                            "() => { const e=document.querySelector('[data-random-chain-preview]');"
                            " return e ? (e.innerText||'').trim() : ''; }")
                        page.screenshot(path=str(shots / f"{args.label}_random_draft_390.jpg"),
                                        type="jpeg", quality=78)
                    except Exception as exc:
                        errors.append("configure: " + str(exc))
                report["widths"][str(w)] = meas
                ctx.close()
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
        log.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
