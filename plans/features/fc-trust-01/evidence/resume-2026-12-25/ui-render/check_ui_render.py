"""FCT-901/902 rendered UI check (local candidate web/index.html + static).

Serves the real candidate page/static on loopback and stubs `/api/*`:
temporal aggregate + run detail use the real R3 result's run/evidence/trace.
No production/network calls. Run:
  /scratch/r05-venv312/bin/python plans/features/fc-trust-01/evidence/resume-2026-12-25/ui-render/check_ui_render.py
"""
from __future__ import annotations
import json
import os
import pathlib
import socket
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = next(p for p in [HERE, *HERE.parents] if (p / "web" / "index.html").is_file())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402
import tools.ui_mod_acl_m4_catalog_e2e as e2e  # noqa: E402

EVIDENCE = HERE.parent / "available-model" / "results"
RESULT = json.loads((EVIDENCE / "R3_future_rule_document.json").read_text(encoding="utf-8"))
RUN = dict(RESULT["factcheck_runs"][0])
STAGE_TRACE = list(RUN.get("stage_trace") or [])
CT = next((dict(item) for item in reversed(STAGE_TRACE)
           if isinstance(item, dict) and item.get("stage") == "claim_trace"), None)
if CT is not None:
    CT.pop("stage", None)
    CT.pop("outcome", None)
    RUN["claim_trace"] = CT
EVIDENCE_ROWS = list(RESULT.get("factcheck_evidence") or [])

AGGREGATE = {
    "runs": 1,
    "truncated": False,
    "execution_status": {"complete": 1, "partial": 0,
                         "technical_unverified": 0, "unknown": 0},
    "snippet_only_share": None,
    "date_unknown_share": 0.0,
    "verdict_mismatch_share": 0.0,
    "entity_collision_share": None,
    "media_partial_share": 0.0,
    "coverage": {"extracted_claims": 2, "checked_claims": 2,
                 "unchecked_claims": 0, "queries_attempted": 4,
                 "queries_used": 4, "off_topic_sources_dropped": 0,
                 "source_unreadable": 0, "source_extract_failed": 0},
    "provider_stats": {
        "calls": 4,
        "by_provider": {"tavily": 3, "controlled_search": 1},
        "outcomes": {"tavily": {"ok": 2, "error": 1},
                     "controlled_search": {"ok": 1}},
        "failure_reasons": {"rate_limit": 2, "timeout": 1},
    },
    "pages": {"evidence_rows": 2, "known_opened": 2, "opened": 2,
              "unopened": 0, "opened_unknown": 0},
    "evidence_decisions": {
        "relations": {"support": 1, "refute": 2, "partial": 1,
                      "context": 1, "no_relation": 3, "unknown": 1},
        "roles": {"supports": 1, "contradicts": 1, "qualifies": 1,
                  "background_only": 2, "irrelevant": 1},
        "part_reasons": {"insufficient_evidence": 3, "no_relation": 1,
                         "source_unreadable": 1},
        "accepted_blocks": 2, "rejected_writer_runs": 1,
    },
    "latency": {"samples": 4, "avg_ms": 50.0, "median_ms": 50.0,
                "max_ms": 80.0},
    "model_usage": {"calls": 3, "input": 1200, "output": 300, "total": 1500},
}
COMPACT_ROW = {
    "run_id": RUN.get("run_id"), "created_at": RUN.get("created_at"),
    "chat_id": RUN.get("chat_id"),
    "assessment_mode": RUN.get("assessment_mode"),
    "factual_verdict": RUN.get("factual_verdict"),
    "temporal_status": RUN.get("temporal_status"),
    "date_source": RUN.get("date_source"),
    "cache_hit": bool(RUN.get("cache_hit")),
    "fallback_used": bool(RUN.get("fallback_used")),
}


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main() -> int:
    e2e.PORT = _free_port()
    httpd = e2e._start_server()
    shots = HERE
    report = {"candidate_head": os.popen("git rev-parse HEAD").read().strip(),
              "source_result": str((EVIDENCE / "R3_future_rule_document.json").relative_to(ROOT)),
              "viewports": {}, "errors": []}

    def handle(route):
        req = route.request
        url = req.url.split("?")[0]
        if url.endswith("/api/factcheck/temporal/aggregate"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(AGGREGATE, ensure_ascii=False))
            return
        if url.endswith("/api/factcheck/temporal/runs"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"runs": [COMPACT_ROW]},
                                          ensure_ascii=False))
            return
        if "/api/factcheck/temporal/runs/" in url:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"run": RUN,
                                           "evidence": EVIDENCE_ROWS},
                                          ensure_ascii=False))
            return
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(e2e._stub_for(url), ensure_ascii=False))

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=["--no-sandbox"])
            except Exception:
                browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                             args=["--no-sandbox"])
            for (w, h) in [(1440, 900), (390, 844), (320, 568)]:
                ctx = browser.new_context(
                    viewport={"width": w, "height": h}, device_scale_factor=1,
                    is_mobile=w <= 430, has_touch=w <= 430)
                ctx.add_init_script(e2e.TMA_STUB)
                ctx.route("**/api/**", handle)
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda exc, b=errs: b.append("pageerror: " + str(exc)[:240]))
                page.on("console", lambda m, b=errs: b.append("console: " + m.text[:240])
                        if m.type == "error" else None)
                page.goto("http://127.0.0.1:%d/web/index.html#/oversight?tab=memory" % e2e.PORT,
                          wait_until="load")
                page.wait_for_selector("[data-fc-aggregate]", timeout=20000)
                page.wait_for_function(
                    "() => document.querySelectorAll('#temporal-factcheck-block tbody tr').length > 0",
                    timeout=20000)
                page.wait_for_timeout(350)
                agg = page.evaluate("""() => {
                  const el = document.querySelector('[data-fc-aggregate]');
                  const cs = getComputedStyle(el);
                  const r = el.getBoundingClientRect();
                  return {text: el.innerText, whiteSpace: cs.whiteSpace,
                    lineCount: el.innerText.split('\\n').length,
                    scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
                    left: r.left, right: r.right};
                }""")
                agg_text = agg["text"]
                agg_shots = shots / ("aggregate-%sx%s.png" % (w, h))
                page.locator("[data-fc-aggregate]").screenshot(path=str(agg_shots))
                page.locator("#temporal-factcheck-block tbody tr").first.click()
                page.wait_for_selector("[data-fc-claim-trace]", timeout=20000)
                page.wait_for_timeout(250)
                detail = page.evaluate("""() => {
                  const trace = document.querySelector('[data-fc-claim-trace]');
                  const first = trace.querySelector('.fc-trace-line');
                  const card = trace.closest('.card');
                  const tr = trace.getBoundingClientRect();
                  const cr = card.getBoundingClientRect();
                  const modalText = (trace.closest('.modal-backdrop') || card).innerText;
                  const csTrace = getComputedStyle(trace);
                  const csLine = first ? getComputedStyle(first) : null;
                  const labels = Array.from(card.querySelectorAll('.badge'))
                    .map(x => (x.textContent || '').trim());
                  return {
                    trace_text: trace.innerText,
                    trace_whiteSpace: csTrace.whiteSpace,
                    line_whiteSpace: csLine ? csLine.whiteSpace : null,
                    line_overflowWrap: csLine ? csLine.overflowWrap : null,
                    line_wordBreak: csLine ? csLine.wordBreak : null,
                    trace_scrollWidth: trace.scrollWidth,
                    trace_clientWidth: trace.clientWidth,
                    trace_left: tr.left, trace_right: tr.right,
                    card_left: cr.left, card_right: cr.right,
                    card_top: cr.top, card_bottom: cr.bottom,
                    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
                    doc_scrollWidth: document.documentElement.scrollWidth,
                    modal_text: modalText,
                    labels: labels,
                  };
                }""")
                modal_shots = shots / ("modal-%sx%s.png" % (w, h))
                page.locator(".modal-backdrop .card").first.screenshot(path=str(modal_shots))
                vp = {
                    "aggregate": agg,
                    "trace": detail,
                    "screenshots": [str(agg_shots.relative_to(ROOT)),
                                    str(modal_shots.relative_to(ROOT))],
                    "errors": errs,
                }
                report["viewports"]["%dx%d" % (w, h)] = vp

                # Assertions
                if errs:
                    report["errors"].append("%dx%d console/page errors: %s" % (w, h, errs))
                if agg["whiteSpace"] not in ("pre-wrap", "break-spaces"):
                    report["errors"].append("%dx%d aggregate white-space=%s" %
                                            (w, h, agg["whiteSpace"]))
                if agg["lineCount"] < 5:
                    report["errors"].append("%dx%d aggregate lines=%s" %
                                            (w, h, agg["lineCount"]))
                for label in ["частично подтверждает", "не относится к тезису",
                              "только фон", "нерелевантно", "опровергает",
                              "недостаточно доказательств",
                              "источник недоступен для чтения",
                              "превышен лимит запросов провайдера",
                              "провайдер не ответил вовремя"]:
                    if label not in agg_text:
                        report["errors"].append("%dx%d aggregate missing label %r" %
                                                (w, h, label))
                for raw in ["no_relation", "background_only", "contradicts",
                            "irrelevant", "insufficient_evidence",
                            "source_unreadable", "rate_limit", "timeout",
                            "provider_timeout"]:
                    if raw in agg_text:
                        report["errors"].append("%dx%d aggregate raw enum %r" %
                                                (w, h, raw))
                for expected in ["отказы: превышен лимит запросов провайдера ×2",
                                 "провайдер не ответил вовремя ×1",
                                 "причины: недостаточно доказательств ×3",
                                 "не относится к тезису ×1",
                                 "источник недоступен для чтения ×1"]:
                    if expected not in agg_text:
                        report["errors"].append(
                            "%dx%d aggregate missing expected line fragment %r" %
                            (w, h, expected))
                if detail["trace_whiteSpace"] not in ("pre-wrap", "break-spaces"):
                    report["errors"].append("%dx%d trace white-space=%s" %
                                            (w, h, detail["trace_whiteSpace"]))
                if detail["line_overflowWrap"] not in ("anywhere", "break-word"):
                    report["errors"].append("%dx%d trace overflow-wrap=%s" %
                                            (w, h, detail["line_overflowWrap"]))
                if detail["trace_scrollWidth"] > detail["trace_clientWidth"]:
                    report["errors"].append(
                        "%dx%d trace overflow: scrollWidth=%s > clientWidth=%s" %
                        (w, h, detail["trace_scrollWidth"],
                         detail["trace_clientWidth"]))
                modal_text = detail["modal_text"]
                if "опровергает" not in modal_text:
                    report["errors"].append("%dx%d modal missing contradicts->опровергает" % (w, h))
                if "не относится к тезису" not in modal_text:
                    report["errors"].append("%dx%d modal missing no_relation label" % (w, h))
                for raw in ["contradicts", "no_relation", "background_only",
                            "irrelevant"]:
                    if raw in modal_text:
                        report["errors"].append("%dx%d modal raw enum %r" %
                                                (w, h, raw))
                if detail["card_left"] < -1 or detail["card_right"] > detail["innerWidth"] + 1:
                    report["errors"].append(
                        "%dx%d modal outside viewport: left=%s right=%s vw=%s" %
                        (w, h, detail["card_left"], detail["card_right"],
                         detail["innerWidth"]))
                if detail["doc_scrollWidth"] > detail["innerWidth"] + 1:
                    report["errors"].append(
                        "%dx%d page horizontal scroll: doc=%s vw=%s" %
                        (w, h, detail["doc_scrollWidth"], detail["innerWidth"]))
                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()

    (HERE / "render-results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"viewports": list(report["viewports"]),
                      "errors": report["errors"]}, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
