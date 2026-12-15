# Independent MCP Browser Use (own Chromium) render of the deterministic
# checkup final-text isolated viewer. Evidence only; no product edits.
import json
import time

EVIDENCE = "/scratch/worktrees/b09e23f3a1543f6e/PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1/evidence/prompt-library-inheritance-checkup-visual-f1"
VIEWER = "file://" + EVIDENCE + "/raw/checkup_message_viewer.html"
SHOTS = EVIDENCE + "/shots"
CHECKS = EVIDENCE + "/checks"


def run_viewer():
    checks = []

    def add(name, ok, details=""):
        checks.append({"name": name, "ok": bool(ok),
                       "details": str(details)[:600]})
        if not ok:
            print("BU-VIEWER-FAIL:", name, str(details)[:300])

    try:
        t = new_tab(VIEWER)
        print("viewer tab", t)
    except Exception:
        goto_url(VIEWER)
    wait_for_load()
    for width, height, label in ((1440, 900, "1440x900"),
                                 (390, 844, "390x844"),
                                 (320, 640, "320x640")):
        cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
            deviceScaleFactor=1, mobile=(width <= 430))
        goto_url(VIEWER)
        wait_for_load()
        time.sleep(0.3)
        m = js("""(() => {
            const b = document.getElementById('msg');
            const cs = getComputedStyle(b);
            const r = b.getBoundingClientRect();
            const txt = b.textContent || '';
            const errs = window.__buErrors || [];
            return {
              len: txt.length,
              text: txt,
              hscroll: document.documentElement.scrollWidth - window.innerWidth,
              rect: {left:+r.left.toFixed(1), right:+r.right.toFixed(1),
                     width:+r.width.toFixed(1), height:+r.height.toFixed(1)},
              fontSize: cs.fontSize, lineHeight: cs.lineHeight,
              whiteSpace: cs.whiteSpace,
              overflowWrap: cs.overflowWrap,
              clipped: b.scrollWidth > b.clientWidth + 1
                       || b.scrollHeight > b.clientHeight + 1,
            };
        })()""")
        add("%s: no horizontal overflow" % label, m["hscroll"] <= 1,
            m["hscroll"])
        add("%s: bubble inside viewport" % label,
            m["rect"]["left"] >= 0
            and m["rect"]["right"] <= width + 1, m["rect"])
        add("%s: message not clipped" % label, not m["clipped"], m["clipped"])
        add("%s: readable text style" % label,
            float(m["fontSize"].replace("px", "")) >= 14
            and m["lineHeight"] not in ("normal", ""),
            {"fontSize": m["fontSize"], "lineHeight": m["lineHeight"]})
        add("%s: no raw tool marker in public text" % label,
            "STRUCTURED_TOOL_RAW_MARKER" not in m["text"]
            and "raw_field" not in m["text"]
            and "Проверил актуальный код и журналы" in m["text"],
            "clean+final text present")
        capture_screenshot(SHOTS + "/bu_checkup_message_%s.png" % label)
    out = {
        "mode": "independent MCP Browser Use browser_exec, own Chromium "
                "(not Playwright), isolated deterministic viewer",
        "candidate_source_commit": "23bfdfccfc0fed478d4ca7fde7fb059ec2981d68",
        "evidence_branch_head": "19b3e74cd0b0469b862f1256c08ece72e6cedba6",
        "viewer": VIEWER,
        "checks": checks,
        "total_checks": len(checks),
        "failed_checks": sum(1 for c in checks if not c["ok"]),
    }
    with open(CHECKS + "/browser-use-checkup-viewer.json", "w",
              encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print("BU-VIEWER CHECKS=%d FAILED=%d" % (
        out["total_checks"], out["failed_checks"]))


run_viewer()
