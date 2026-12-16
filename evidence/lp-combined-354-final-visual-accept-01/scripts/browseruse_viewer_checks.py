# Independent MCP Browser Use (browser_exec, own Chromium, NOT Playwright)
# rendered viewer checks for LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01.
# Executed inside browser_exec; helpers new_tab/goto_url/js/cdp/
# capture_screenshot/wait_for_load/list_tabs/close_tab are provided.
import json
import os
import re
import time
from pathlib import Path

EVIDENCE = ("/scratch/worktrees/b09e23f3a1543f6e/"
            "LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01/evidence/"
            "lp-combined-354-final-visual-accept-01")
JSON_DIR = EVIDENCE + "/json"
CHECKS_DIR = EVIDENCE + "/checks"
PNG_DIR = EVIDENCE + "/png"
FORBIDDEN_VISIBLE = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "undefined", "NaN",
    "[object", "data-shop-", "sp:", "gate_disabled", "budget_skip",
    "STRUCTURED_TOOL_RAW_MARKER", "raw_field",
)
VIEWPORTS = (("desktop1440", 1440, 900), ("mobile390", 390, 844))
SHOT_MOBILE_SCENARIOS = {
    "lp-combined-tg-group-personality-owner",
    "lp-combined-tg-shop-telegram-active-history",
    "lp-combined-tg-shop-telegram-image-pack",
    "lp-combined-tg-shop-telegram-vote-active",
    "lp-combined-tg-checkup-prompt-states",
    "lp-combined-tg-neutral-fallback",
    "lp-combined-tg-shop-telegram-late-result",
    "lp-combined-tg-shop-telegram-expired-stale",
    "lp-combined-tg-shop-telegram-t01-active-refresh",
    "lp-combined-tg-shop-telegram-t01-edge-votes",
    "lp-combined-tg-shop-moderation-deferred",
    "lp-combined-tg-shop-moderation-restore-applied",
    "lp-combined-tg-shop-moderation-restore-deferred",
    "lp-combined-p0d-law14-outage-authorial-fallback",
    "lp-combined-p0d-law14-equal-random-choice",
    "lp-combined-p0d-law14-delivery-dedup",
}


def _norm(text):
    return re.sub(r"\s+", " ", str(text or "").replace("★", "⭐")).strip()


def _has_forbidden(text):
    value = str(text or "")
    for token in FORBIDDEN_VISIBLE:
        if token in value:
            return token
    return None


def run_viewer_checks():
    manifest = json.loads(
        Path(JSON_DIR + "/rendered_runs.json").read_text(encoding="utf-8"))
    files = []
    checks = []
    observations = []
    page_errors_total = []
    console_errors_total = []

    def check(name, cond, detail=None):
        ok = bool(cond)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print("BU-VIEWER-FAIL:", name, str(detail)[:450])
        return ok

    try:
        tabs = list_tabs(include_chrome=False)
        for tab in tabs:
            url = str(tab.get("url") or "")
            if (EVIDENCE + "/raw/render/") in url or url.startswith("file://" + EVIDENCE):
                try:
                    close_tab(tab.get("targetId") or tab.get("target_id") or tab)
                except Exception:
                    try:
                        close_tab()
                    except Exception:
                        pass
    except Exception as exc:
        print("tab cleanup note:", exc)

    # Open our own tab first, then install error/console capture so it
    # applies to every subsequent document navigation in that tab.
    new_tab("about:blank")
    wait_for_load()
    capture_installed = False
    try:
        cdp("Page.enable")
        cdp("Page.addScriptToEvaluateOnNewDocument", source=r"""
window.__buErrors = [];
window.__buConsoleErrors = [];
window.addEventListener('error', function(e){
  window.__buErrors.push(String((e && (e.message || e.error)) || e));
});
window.addEventListener('unhandledrejection', function(e){
  window.__buErrors.push('rejection:' + String(e && e.reason));
});
(function(){
  var orig = console.error;
  console.error = function(){
    try {
      window.__buConsoleErrors.push(
        Array.prototype.map.call(arguments, function(x){
          return typeof x === 'string' ? x : String(x);
        }).join(' '));
    } catch (_e) {}
    return orig.apply(console, arguments);
  };
})();
""")
        capture_installed = True
    except Exception as exc:
        print("error-capture injection note:", exc)

    first = False
    for item in manifest["runs"]:
        run_id = item["run_id"]
        scenario = item["scenario"]
        html_abs = EVIDENCE + "/" + item["html"]
        url = "file://" + html_abs
        probes = [str(x) for x in (item.get("visible_probes") or [])]
        for label, width, height in VIEWPORTS:
            cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
                deviceScaleFactor=1, mobile=(width < 500))
            if first:
                new_tab(url)
                first = False
            else:
                goto_url(url)
            wait_for_load()
            time.sleep(0.35)
            m = js("""(() => {
              const transcript = document.querySelector('#transcript');
              const clone = transcript ? transcript.cloneNode(true) : null;
              if (clone) clone.querySelectorAll(
                'details.tech, details.msg-raw').forEach(e => e.remove());
              const kbdBtns = [...document.querySelectorAll('#transcript .kbd-btn')];
              const kbd = kbdBtns.map(el => {
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                return {
                  text: (el.innerText || '').trim(),
                  title: el.getAttribute('title') || '',
                  left: Math.round(r.left * 10) / 10,
                  right: Math.round(r.right * 10) / 10,
                  width: Math.round(r.width * 10) / 10,
                  height: Math.round(r.height * 10) / 10,
                  fontSize: cs.fontSize,
                  clipped: el.scrollWidth > el.clientWidth + 1
                    || el.scrollHeight > el.clientHeight + 1,
                };
              });
              return {
                innerWidth: window.innerWidth,
                docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                transcriptOverflow: transcript ? transcript.scrollWidth - transcript.clientWidth : 0,
                transcriptText: clone ? clone.innerText : '',
                kbd: kbd,
                badge: (document.querySelector('.badge.sim') || {}).innerText || '',
                banner: (document.querySelector('.sim-banner') || {}).innerText || '',
                verdictBadge: (document.querySelector('#verdict-badge') || {}).innerText || '',
                checkCount: document.querySelectorAll('#checks-body .check').length,
                checkBad: document.querySelectorAll('#checks-body .check.bad').length,
                messageCount: document.querySelectorAll('#transcript .item').length,
                buErrors: window.__buErrors || [],
                buConsoleErrors: window.__buConsoleErrors || [],
              };
            })()""")
            prefix = "bu.viewer.%s.%s" % (scenario, label)
            check(prefix + ".error_capture_active",
                  capture_installed
                  and isinstance(m.get("buErrors"), list)
                  and isinstance(m.get("buConsoleErrors"), list),
                  {"capture_installed": capture_installed,
                   "has_errors_key": "buErrors" in m})
            check(prefix + ".no_doc_overflow",
                  m["docOverflow"] <= 1, m["docOverflow"])
            check(prefix + ".no_transcript_overflow",
                  m["transcriptOverflow"] <= 1, m["transcriptOverflow"])
            check(prefix + ".simulation_badge",
                  "не реальный Telegram" in m["badge"]
                  and "виртуальный чат" in m["banner"],
                  {"badge": m["badge"], "banner": m["banner"][:120]})
            exp_v = str(item.get("verdict") or "")
            exp_label = {"PASS": "Пройдено", "FAIL": "Не пройдено",
                         "PARTIAL": "Частично"}.get(exp_v, exp_v)
            check(prefix + ".verdict_badge_matches_run",
                  exp_v in m["verdictBadge"]
                  or exp_label in m["verdictBadge"],
                  {"expected": exp_v, "expected_label": exp_label,
                   "actual": m["verdictBadge"]})
            check(prefix + ".transcript_nonempty",
                  m["messageCount"] >= 1, m["messageCount"])
            check(prefix + ".no_page_errors",
                  not m["buErrors"], m["buErrors"][:4])
            check(prefix + ".no_console_errors",
                  not m["buConsoleErrors"], m["buConsoleErrors"][:4])
            if m["buErrors"]:
                page_errors_total.append(
                    {"run_id": run_id, "viewport": label,
                     "errors": m["buErrors"][:5]})
            if m["buConsoleErrors"]:
                console_errors_total.append(
                    {"run_id": run_id, "viewport": label,
                     "errors": m["buConsoleErrors"][:5]})
            visible = _norm(m["transcriptText"])
            forbidden = _has_forbidden(visible)
            check(prefix + ".no_internal_tokens_in_visible_text",
                  forbidden is None,
                  {"token": forbidden, "sample": visible[:500]})
            for probe in probes:
                check(prefix + ".visible_probe_%d" % (
                    int(__import__("hashlib").sha1(
                        probe.encode("utf-8")).hexdigest()[:8], 16)),
                    _norm(probe) in visible,
                    {"probe": probe, "transcript_head": visible[:650]})
            kbd = m["kbd"]
            kbd_bad = [b for b in kbd
                       if b["left"] < -1 or b["right"] > width + 1
                       or b["clipped"]]
            check(prefix + ".keyboard_no_overflow_or_clipping",
                  not kbd_bad, kbd_bad[:4])
            check(prefix + ".keyboard_labels_and_titles",
                  all(b["text"] and b["title"] for b in kbd),
                  [b for b in kbd if not b["text"] or not b["title"]][:4])
            check(prefix + ".keyboard_readable_font",
                  all(float(str(b["fontSize"]).replace("px", "") or 0) >= 12
                      for b in kbd if b["fontSize"]),
                  [b["fontSize"] for b in kbd][:10])
            check(prefix + ".keyboard_min_touch_height",
                  all(b["height"] >= 24 for b in kbd),
                  [{"text": b["text"], "height": b["height"]}
                   for b in kbd if b["height"] < 24][:5])
            shot_path = None
            if label == "desktop1440" or scenario in SHOT_MOBILE_SCENARIOS:
                shot_path = PNG_DIR + "/bu-viewer-%s-%s.png" % (run_id, label)
                try:
                    capture_screenshot(shot_path)
                except Exception as exc:
                    check(prefix + ".screenshot_captured", False, str(exc))
            observations.append({
                "run_id": run_id, "scenario": scenario, "viewport": label,
                "width": width, "height": height,
                "doc_overflow": m["docOverflow"],
                "transcript_overflow": m["transcriptOverflow"],
                "message_count": m["messageCount"],
                "check_rows": m["checkCount"],
                "check_bad_rows": m["checkBad"],
                "verdict_badge": m["verdictBadge"],
                "keyboard_count": len(kbd),
                "keyboard_min_height": min([b["height"] for b in kbd],
                                           default=None),
                "keyboard_min_font": min([b["fontSize"] for b in kbd],
                                         default=None),
                "screenshot": (Path(shot_path).relative_to(EVIDENCE).as_posix()
                               if shot_path else None),
                "page_errors": m["buErrors"],
                "console_errors": m["buConsoleErrors"],
            })

    failed = [c for c in checks if not c["ok"]]
    out = {
        "driver": "independent MCP Browser Use browser_exec own Chromium "
                  "(NOT Playwright) over local virtual_sim_viewer HTML",
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "viewports": [list(v) for v in VIEWPORTS],
        "runs_total": manifest["runs_total"],
        "checks_total": len(checks),
        "checks_passed": len(checks) - len(failed),
        "checks_failed": failed,
        "checks": checks,
        "observations": observations,
        "page_errors_total": page_errors_total,
        "console_errors_total": console_errors_total,
    }
    Path(CHECKS_DIR + "/browseruse-viewer.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Browser Use viewer checks — LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01",
        "candidate=c14067c2da9160f0bd863d94dc60af9224dfd406 "
        "tree=ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "driver=independent MCP browser_exec own Chromium (not Playwright)",
        "runs=%d total=%d passed=%d failed=%d page_errors=%d console_errors=%d"
        % (manifest["runs_total"], len(checks), out["checks_passed"],
           len(failed), len(page_errors_total), len(console_errors_total)),
    ]
    for item in failed:
        lines.append("FAIL %s: %s" % (item["check"],
                                      str(item["detail"])[:500]))
    if not failed:
        lines.append("ALL_CHECKS_PASS")
    Path(CHECKS_DIR + "/browseruse-viewer.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("BU-VIEWER CHECKS=%d PASSED=%d FAILED=%d" % (
        len(checks), out["checks_passed"], len(failed)))


run_viewer_checks()
