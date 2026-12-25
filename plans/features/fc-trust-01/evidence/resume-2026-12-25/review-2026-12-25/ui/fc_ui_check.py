"""Temporary read-only UI render check for FC-TRUST-01 temporal factcheck panel/modal.

Serves the candidate worktree web/ statically and stubs /api/* via Playwright.
Writes screenshots + JSON result into the review checks directory only.
"""
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer

WT = "/scratch/worktrees/b09e23f3a1543f6e/fc-trust-01-resume-2026-12-25-80bb45b902e4-3eccb681"
OUT = "/workspace/adminbot/evidence/review-source-inputs-fc-trust-resume-2026-12-25/checks/fixed2/ui"
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, os.path.join(WT, "tools"))
sys.path.insert(0, WT)
import ui_round1025_matrix as M  # noqa: E402
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
from services.module_registry import registry_for_frontend  # noqa: E402
MODULES_DTO = registry_for_frontend()

PORT = 8891
CHAT_ID = -1001234567890
NOW = 1797854400

LONG_URL = ("https://example.org/news/2026/11/very-long-path-segment-for-overflow-"
            "testing-temporary-factcheck-evidence-card?utm_source=adminbot&"
            "utm_campaign=long-url-check-0123456789abcdef")
LONG_SUPPORT = ("Длинная выдержка из источника для проверки переноса строк и "
                "отсутствия горизонтального переполнения карточки доказательства. " * 4)
DIGEST_A = "df79de32764e9c70b0ed3f21411bffdff5c00b509d65108f7acb4d0cf524da2c"
DIGEST_B = "9e08e4c1d6ed811eb38422ee9fc18c83498282d3c00f2dbd2189c5f821ed94f1"

AGG_FULL = {
    "runs": 12,
    "evidence_rows": 18,
    "execution_status": {"complete": 10, "partial": 1, "technical_unverified": 1},
    "execution_cause": {"provider_timeout": 1},
    "snippet_only_share": 0.1667,
    "date_unknown_share": 0.0833,
    "off_topic_share": 0.0,
    "source_unreadable_share": 0.0833,
    "budget_exhausted_share": 0.0,
    "provider_failed_share": 0.0833,
    "entity_collision_share": None,
    "media_partial_share": 0.25,
    "verdict_mismatch_share": 0.0,
    "fallback_share": 0.0,
    "counters": {},
    "shares": {},
    "coverage": {
        "total_claims": 20, "claims_searched": 17, "extracted_claims": 20,
        "checked_claims": 17, "unchecked_claims": 3,
        "queries_attempted": 24, "queries_used": 21,
        "off_topic_sources_dropped": 4,
        "source_unreadable": 1, "source_extract_failed": 2,
    },
    "pages": {"evidence_rows": 18, "opened": 15, "known_opened": 16,
              "opened_unknown": 2},
    "provider_stats": {
        "calls": 24,
        "by_provider": {"tavily": 18, "controlled_search": 6},
        "failure_reasons": {"rate_limit": 2, "timeout": 1},
    },
    "evidence_decisions": {
        "relations": {"support": 8, "refute": 2, "no_relation": 5, "context": 3},
        "roles": {"supports": 7, "contradicts": 2, "qualifies": 3,
                  "background_only": 4, "irrelevant": 2},
        "part_reasons": {"insufficient_evidence": 3, "no_relation": 1},
        "accepted_blocks": 9, "rejected_writer_runs": 2,
    },
    "latency": {"samples": 12, "avg_ms": 1234.5, "median_ms": 1100,
                "max_ms": 2700},
    "model_usage": {"calls": 60, "input": 42000, "output": 8000,
                    "total": 50000},
    "limit": 100,
    "truncated": False,
    "period": {"since": None, "until": None},
}

AGG_NULL = {
    "runs": 0,
    "execution_status": None,
    "snippet_only_share": None,
    "date_unknown_share": None,
    "verdict_mismatch_share": None,
    "entity_collision_share": None,
    "media_partial_share": None,
    "coverage": None,
    "provider_stats": None,
    "pages": None,
    "evidence_decisions": None,
    "latency": None,
    "model_usage": None,
    "limit": 100,
    "truncated": False,
    "period": {"since": None, "until": None},
}

RUNS_FULL = {
    "runs": [
        {"run_id": "tfr-full-1", "created_at": NOW - 600, "chat_id": CHAT_ID,
         "assessment_mode": "contextual", "factual_verdict": "supported",
         "temporal_status": "current", "date_source": "telegram_origin",
         "cache_hit": False, "fallback_used": False},
        {"run_id": "tfr-full-2", "created_at": NOW - 3600, "chat_id": CHAT_ID,
         "assessment_mode": "current", "factual_verdict": "old_but_valid",
         "temporal_status": "stale", "date_source": "repost_header",
         "cache_hit": True, "fallback_used": False},
    ],
}

CLAIM_TRACE_FULL = {
    "stage": "claim_trace",
    "outcome": "success",
    "search_status": "source_read",
    "target": {
        "chat_id": CHAT_ID, "target_tg_message_id": 1101,
        "trigger_tg_message_id": 5000,
        "claim_digest": DIGEST_A, "claim_chars": 172, "source_type": "text",
    },
    "claims": [
        {
            "claim_id": "c1", "claim_digest": DIGEST_A, "claim_chars": 172,
            "claim_type": "fact",
            "part_verdict": {
                "factual_verdict": "supported", "status_detail": "verified",
                "claim_outcome": "confirmed",
                "claim_reason": "источник подтверждает предложение; решение не принято",
            },
            "queries": [
                {"text": "очень длинный поисковый запрос про предложение "
                         "перенести новогодние выходные на май 2027 года",
                 "provider": "tavily", "outcome": "ok", "cause": "",
                 "latency_ms": 812},
                {"text": "второй запрос про дату публикации 10.11.2026",
                 "provider": "controlled_search", "outcome": "error",
                 "cause": "rate_limited", "latency_ms": 1500},
            ],
            "candidates": [
                {"doc_id": "doc-1", "url": LONG_URL, "opened": True},
                {"doc_id": "doc-2", "url": "https://example.org/snippet-only",
                 "opened": False},
            ],
            "fetched_passages": [
                {"evidence_id": "ev-1", "relation": "supports",
                 "strength": "direct", "opened": True,
                 "passage_digest": DIGEST_B, "passage_chars": 305},
                {"evidence_id": "ev-2", "relation": "background_only",
                 "strength": "", "opened": False,
                 "passage_digest": DIGEST_A, "passage_chars": 125},
            ],
            "semantic_relations": [
                {"relation": "support", "doc_id": "doc-1",
                 "rationale_digest": DIGEST_A, "rationale_chars": 113},
                {"relation": "no_relation", "doc_id": "doc-2",
                 "rationale_digest": DIGEST_B, "rationale_chars": 54},
            ],
        },
        {
            "claim_id": "c2", "claim_digest": DIGEST_B, "claim_chars": 86,
            "claim_type": "fact",
            "part_verdict": {
                "factual_verdict": "refuted", "status_detail": "refuted",
                "claim_outcome": "refuted", "claim_reason": "",
            },
            "queries": [],
            "candidates": [],
            "fetched_passages": [
                {"evidence_id": "ev-3", "relation": "contradicts",
                 "strength": "indirect", "opened": True,
                 "passage_digest": DIGEST_A, "passage_chars": 90},
            ],
            "semantic_relations": [],
        },
    ],
    "final_verdict": {
        "factual_verdict": "mixed", "temporal_status": "current",
        "fallback_used": False, "reason": None, "parts_count": 2,
    },
    "writer": {
        "text_source": "writer", "payload_digest": DIGEST_A,
        "payload_chars": 6217, "accepted_blocks": 3, "rejected": False,
        "verdict_text_digest": DIGEST_B, "verdict_text_chars": 250,
    },
}

DETAIL_FULL = {
    "run": {
        "run_id": "tfr-full-1",
        "created_at": NOW - 600,
        "claim_text": ("Очень длинное утверждение для проверки переноса строк "
                       "в модалке временного фактчека: депутат Сергей Миронов "
                       "предложил перенести часть новогодних выходных на май "
                       "2027 года. " * 3),
        "original_published_at": 1794312000,
        "original_published_precision": "day",
        "repost_received_at": 1797853800,
        "analysis_as_of": NOW,
        "claim_period_from": None,
        "claim_period_to": None,
        "date_source": "telegram_origin",
        "date_uncertainty": {"conflicts": [], "summary": ""},
        "assessment_mode": "contextual",
        "factual_verdict": "supported",
        "temporal_status": "current",
        "fallback_used": False,
        "cache_hit": False,
        "verdict_uncertainty": {
            "summary": "Предложение подтверждено; решение о переносе не принято.",
            "verified_blocks": [],
        },
        "verdict_text": ("Пост от 10.11.2026 не врёт в главном: Сергей Миронов "
                         "действительно предложил перенести часть новогодних "
                         "выходных на май 2027 года. " * 2),
        "stage_trace": [
            {"stage": "target_resolve", "outcome": "success"},
            {"stage": "claim_decompose", "outcome": "success"},
            {"stage": "claim_trace", **{k: v for k, v in CLAIM_TRACE_FULL.items()
                                        if k not in ("stage", "outcome")},
             "outcome": "success"},
            {"stage": "deliver", "outcome": "success",
             "sent": {"text_digest": DIGEST_B, "chars": 550}},
        ],
        "claim_trace": {k: v for k, v in CLAIM_TRACE_FULL.items()
                        if k not in ("stage", "outcome")},
        "pipeline_version": "tf3",
        "tz_resolution_version": "tzr1",
        "reason": None,
    },
    "evidence": [
        {"evidence_id": "ev-1", "url": LONG_URL, "relation": "supports",
         "opened": True, "strength": "direct", "published_at": 1794333600,
         "published_at_source": "meta", "support": LONG_SUPPORT,
         "source_kind": "secondary", "claim_part": None, "source_ref": None,
         "temporal_relevance": None, "retrieved_at": NOW},
        {"evidence_id": "ev-2", "url": "https://example.org/future-rule-2026-12-21",
         "relation": None, "opened": False, "strength": "",
         "published_at": None, "published_at_source": None,
         "support": "Небольшой сниппет без открытия страницы.",
         "source_kind": "secondary", "claim_part": None, "source_ref": None,
         "temporal_relevance": None, "retrieved_at": NOW},
        {"evidence_id": "ev-3",
         "url": "https://example.org/news/2026/11/alt-very-long-url-without-breaks-"
                "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
         "relation": "contradicts", "opened": True, "strength": "indirect",
         "published_at": 1794333600, "published_at_source": None,
         "support": "Косвенное опровержение для проверки бейджа.",
         "source_kind": "secondary", "claim_part": None, "source_ref": None,
         "temporal_relevance": None, "retrieved_at": NOW},
    ],
}

DETAIL_EMPTY = {
    "run": {
        "run_id": "tfr-empty-1",
        "created_at": NOW - 60,
        "claim_text": "Короткое утверждение без доказательств",
        "original_published_at": None,
        "original_published_precision": None,
        "repost_received_at": None,
        "analysis_as_of": NOW,
        "claim_period_from": None,
        "claim_period_to": None,
        "date_source": None,
        "date_uncertainty": {},
        "assessment_mode": "contextual",
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown",
        "fallback_used": False,
        "cache_hit": False,
        "verdict_uncertainty": None,
        "verdict_text": "",
        "stage_trace": [{"stage": "target_resolve", "outcome": "failed",
                         "reason": "no_data"}],
        "claim_trace": None,
        "pipeline_version": "tf3",
        "tz_resolution_version": "tzr1",
        "reason": "insufficient_data",
    },
    "evidence": [],
}

STATE = {"mode": "full"}


def api_handler(route):
    req = route.request
    url = req.url
    path = url.split("?")[0]

    def fulfill(payload, status=200):
        route.fulfill(status=status, content_type="application/json",
                      body=json.dumps(payload, ensure_ascii=False))

    if path.endswith("/api/me"):
        return fulfill(M.ME_JSON)
    if path.endswith("/api/config"):
        cfg = json.loads(json.dumps(M.CONFIG_STUB))
        cfg["modules"] = MODULES_DTO
        return fulfill(cfg)
    if path.endswith("/api/access/me"):
        return fulfill({"is_local_admin": False, "permissions": {}})
    if path.endswith("/api/access/chats"):
        return fulfill([{"chat_id": CHAT_ID, "title": "Audit Chat",
                         "is_dm": False, "photo_file_id": None,
                         "access": "admin"}])
    if path.endswith("/api/factcheck/temporal/aggregate"):
        payload = AGG_NULL if STATE["mode"] == "empty" else AGG_FULL
        return fulfill(payload)
    if path.endswith("/api/factcheck/temporal/runs"):
        return fulfill({"runs": []} if STATE["mode"] == "empty" else RUNS_FULL)
    if "/api/factcheck/temporal/runs/" in path:
        rid = path.rsplit("/", 1)[-1]
        if rid == "tfr-empty-1":
            return fulfill(DETAIL_EMPTY)
        if STATE["mode"] == "empty":
            return fulfill(DETAIL_EMPTY)
        payload = json.loads(json.dumps(DETAIL_FULL))
        payload["run"]["run_id"] = rid
        return fulfill(payload)
    payload = M._stub_for(url)
    return fulfill(payload)


def check_overflow(page):
    return page.evaluate(
        "({doc: document.documentElement.scrollWidth, win: window.innerWidth,"
        " body: document.body ? document.body.scrollWidth : 0})")


def main():
    import playwright.sync_api  # noqa: F401
    from playwright.sync_api import sync_playwright
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), M._Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/web/index.html" % PORT
    result = {"viewports": [], "empty_state": {}, "console_errors": [],
              "screenshots": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                    args=["--no-sandbox"])
        for name, width, height in [("desktop_1440x900", 1440, 900),
                                    ("mobile_390x844", 390, 844),
                                    ("narrow_320x568", 320, 568)]:
            ctx = browser.new_context(viewport={"width": width, "height": height},
                                      device_scale_factor=1)
            ctx.add_init_script(M.TMA_STUB)
            ctx.route("**/api/**", api_handler)
            page = ctx.new_page()
            errs = []
            page.on("console", lambda m: errs.append(m.text[:200])
                    if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)[:200]))
            vp = {"name": name, "width": width, "height": height, "errors": errs}

            # ── Oversight → memory tab: aggregate + runs table ──
            page.goto(base, wait_until="load")
            page.wait_for_timeout(1800)
            page.evaluate("window.location.hash = '#/oversight'")
            page.wait_for_timeout(1000)
            # click memory tab (actual visible tab button)
            clicked = page.evaluate(
                "(() => { const btns = Array.from(document.querySelectorAll("
                "'button')); const b = btns.find(x => (x.textContent || '')"
                ".indexOf('Память и интеллект') >= 0); if (!b) return false;"
                " b.click(); return true; })()")
            vp["memory_tab_clicked"] = clicked
            page.wait_for_timeout(1800)
            agg = page.query_selector("[data-fc-aggregate]")
            vp["aggregate_present"] = agg is not None
            vp["aggregate_text"] = (agg.inner_text() if agg else "")
            vp["aggregate_overflow"] = check_overflow(page)
            vp["aggregate_box"] = (agg.bounding_box() if agg else None)
            vp["aggregate_visible"] = agg.is_visible() if agg else False
            vp["aggregate_computed"] = page.evaluate(
                "(() => { const e = document.querySelector('[data-fc-aggregate]');"
                " if (!e) return null; return {whiteSpace: getComputedStyle(e).whiteSpace,"
                " textContentTail: e.textContent.slice(0, 100),"
                " lineCountVisual: Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight || '16'))}; })()")
            shot = os.path.join(OUT, "aggregate_%s.png" % name)
            page.screenshot(path=shot)
            result["screenshots"].append(shot)

            # runs table count + open first row modal
            rows = page.query_selector_all("#temporal-factcheck-block tbody tr")
            vp["runs_rows"] = len(rows)
            if rows:
                rows[0].click()
                page.wait_for_timeout(1500)
            modal = page.query_selector(".modal-backdrop")
            vp["modal_present"] = modal is not None
            modal_card = page.query_selector(".modal-backdrop .card")
            vp["modal_card_box"] = (modal_card.bounding_box() if modal_card else None)
            trace = page.query_selector("[data-fc-claim-trace]")
            vp["trace_present"] = trace is not None
            vp["trace_visible"] = trace.is_visible() if trace else False
            vp["trace_text_len"] = len(trace.inner_text()) if trace else 0
            vp["trace_text_head"] = (trace.inner_text()[:600] if trace else "")
            vp["trace_text_full"] = (trace.inner_text() if trace else "")
            modal_text = modal.inner_text() if modal else ""
            vp["modal_text_head"] = modal_text[:1200]
            # evidence badges text
            vp["badges_in_modal"] = page.evaluate(
                "Array.from(document.querySelectorAll('.modal-backdrop .badge'))"
                ".map(e => e.textContent.trim())")
            vp["evidence_ids_in_modal"] = page.evaluate(
                "Array.from(document.querySelectorAll('.modal-backdrop .font-mono'))"
                ".map(e => e.textContent.trim()).filter(t => /^ev-/.test(t))")
            # modal geometry / clipping / inner horizontal overflow
            vp["modal_metrics"] = page.evaluate(
                "(() => { const c = document.querySelector('.modal-backdrop .card');"
                " if (!c) return null; const r = c.getBoundingClientRect();"
                " return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,"
                " innerW: window.innerWidth, innerH: window.innerHeight,"
                " scrollW: c.scrollWidth, clientW: c.clientWidth,"
                " scrollH: c.scrollHeight, clientH: c.clientHeight,"
                " overflowX: c.scrollWidth > c.clientWidth + 1}; })()")
            vp["modal_overflow"] = check_overflow(page)
            shot = os.path.join(OUT, "modal_%s.png" % name)
            page.screenshot(path=shot)
            result["screenshots"].append(shot)
            # scroll modal to trace block and screenshot
            if trace:
                trace.scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                vp["modal_metrics_after_scroll"] = page.evaluate(
                    "(() => { const c = document.querySelector('.modal-backdrop .card');"
                    " if (!c) return null; const r = c.getBoundingClientRect();"
                    " return {left: r.left, right: r.right, scrollW: c.scrollWidth,"
                    " clientW: c.clientWidth, innerW: window.innerWidth,"
                    " traceW: (document.querySelector('[data-fc-claim-trace]')"
                    ".getBoundingClientRect()).width}; })()")
                vp["trace_metrics"] = page.evaluate(
                    "(() => { const t = document.querySelector('[data-fc-claim-trace]');"
                    " if (!t) return null; const r = t.getBoundingClientRect();"
                    " return {scrollW: t.scrollWidth, clientW: t.clientWidth,"
                    " width: r.width, overflowX: t.scrollWidth > t.clientWidth + 1}; })()")
                vp["evidence_cards_overflow"] = page.evaluate(
                    "Array.from(document.querySelectorAll('.modal-backdrop .border')).map("
                    "e => ({scrollW: e.scrollWidth, clientW: e.clientWidth,"
                    " overflowX: e.scrollWidth > e.clientWidth + 1}))")
                shot = os.path.join(OUT, "modal_trace_%s.png" % name)
                page.screenshot(path=shot)
                result["screenshots"].append(shot)
            # close modal
            close = page.query_selector(".modal-backdrop button")
            if close:
                close.click()
                page.wait_for_timeout(400)

            # ── workspace factcheck route: runs history + detail button ──
            page.evaluate("window.location.hash = '#/modules/factcheck/overview'")
            page.wait_for_timeout(1800)
            vp["workspace_temporal_block"] = page.evaluate(
                "!!document.querySelector('[data-factcheck-temporal]')")
            btns = page.query_selector_all(
                "[data-factcheck-temporal] [data-temporal-run-btn]")
            vp["workspace_detail_buttons"] = len(btns)
            vp["workspace_text_head"] = page.evaluate(
                "(document.querySelector('[data-factcheck-temporal]')||{}).innerText ? document.querySelector('[data-factcheck-temporal]').innerText.slice(0,500) : ''")
            if btns:
                btns[0].click()
                page.wait_for_timeout(1200)
                vp["workspace_modal_present"] = page.query_selector(
                    ".modal-backdrop") is not None
                vp["workspace_trace_present"] = page.query_selector(
                    "[data-fc-claim-trace]") is not None
                vp["workspace_modal_box"] = page.evaluate(
                    "(() => { const c = document.querySelector("
                    "'.modal-backdrop .card'); if (!c) return null;"
                    " const r = c.getBoundingClientRect(); return {left: r.left,"
                    " right: r.right, innerW: window.innerWidth}; })()")
                shot = os.path.join(OUT, "workspace_modal_%s.png" % name)
                page.screenshot(path=shot)
                result["screenshots"].append(shot)
            vp["final_overflow"] = check_overflow(page)
            result["viewports"].append(vp)
            ctx.close()

        # ── empty/null state check at 390x844 ──
        STATE["mode"] = "empty"
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(M.TMA_STUB)
        ctx.route("**/api/**", api_handler)
        page = ctx.new_page()
        errs = []
        page.on("console", lambda m: errs.append(m.text[:200])
                if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)[:200]))
        page.goto(base, wait_until="load")
        page.wait_for_timeout(1800)
        page.evaluate("window.location.hash = '#/oversight'")
        page.wait_for_timeout(1000)
        page.evaluate(
            "(() => { const b = Array.from(document.querySelectorAll('button'))"
            ".find(x => (x.textContent || '').indexOf('Память и интеллект') >= 0);"
            " if (b) b.click(); })()")
        page.wait_for_timeout(1800)
        agg = page.query_selector("[data-fc-aggregate]")
        empty = {
            "errors": errs,
            "aggregate_text": agg.inner_text() if agg else None,
            "no_null_as_zero_claims": page.evaluate(
                "(() => { const el = document.querySelector('[data-fc-aggregate]');"
                " if (!el) return false; const t = el.textContent;"
                " return t.indexOf('не измеряется') >= 0 &&"
                " t.indexOf('коллизии сущностей: не измеряется') >= 0; })()"),
            "runs_empty_text": page.evaluate(
                "document.querySelector('#temporal-factcheck-block').textContent"
                ".indexOf('прогонов пока нет') >= 0"),
            "overflow": check_overflow(page),
        }
        # open an empty run modal directly through VM (row list is empty)
        page.evaluate("window.__adminbotVm.openTemporalDetail('tfr-empty-1')")
        page.wait_for_timeout(1000)
        modal = page.query_selector(".modal-backdrop")
        empty["empty_modal_present"] = modal is not None
        empty["empty_modal_trace_absent"] = page.query_selector(
            "[data-fc-claim-trace]") is None
        empty["empty_modal_evidence_text"] = page.evaluate(
            "(() => { const m = document.querySelector('.modal-backdrop');"
            " return m ? m.textContent.indexOf('доказательств нет') >= 0 : false; })()")
        empty["empty_modal_overflow"] = check_overflow(page)
        shot = os.path.join(OUT, "empty_state_mobile_390x844.png")
        page.screenshot(path=shot)
        result["screenshots"].append(shot)
        result["empty_state"] = empty
        ctx.close()
        browser.close()
    httpd.shutdown()
    result["console_errors"] = sorted(set(
        e for vp in result["viewports"] for e in vp["errors"]) | set(
        result["empty_state"].get("errors", [])))
    out_json = os.path.join(OUT, "ui-render-result.json")
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({
        "viewports": [{k: v for k, v in vp.items()
                       if k in ("name", "aggregate_present",
                                "aggregate_visible", "runs_rows",
                                "modal_present", "trace_present",
                                "trace_visible", "trace_text_len",
                                "workspace_temporal_block",
                                "workspace_detail_buttons",
                                "workspace_modal_present",
                                "workspace_trace_present",
                                "aggregate_computed",
                                "modal_metrics", "modal_overflow",
                                "workspace_text_head", "trace_metrics",
                                "evidence_cards_overflow",
                                "workspace_modal_box", "final_overflow",
                                "badges_in_modal", "evidence_ids_in_modal")}
                      for vp in result["viewports"]],
        "empty_state": result["empty_state"],
        "console_errors": result["console_errors"],
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
