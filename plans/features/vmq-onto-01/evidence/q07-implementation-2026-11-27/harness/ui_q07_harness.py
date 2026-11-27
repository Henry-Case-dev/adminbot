"""Q-07 UI harness (local only): render the six field states from the
candidate's real `web/index.html` + `web/app.js` with `random.field` payloads
produced by the shipped Python layer. No production access, no login, no deploy.

Surface: existing `/api/status` block -> `Status` tab (`#/`) ->
`data-quantum-analytics` -> `data-quantum-field`.
"""
import argparse
import asyncio
import copy
import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-0049402c"
sys.path.insert(0, WT)
sys.path.insert(0, os.path.join(WT, "tools"))
os.chdir(WT)

from services import mca_random_source as mrs  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.status_service import StatusService  # noqa: E402
import ui_round1025_matrix as M  # noqa: E402

PORT = 8861
NOW = int(time.time())


def spread(total, cells):
    base, extra = divmod(total, cells)
    return [base + (1 if i < extra else 0) for i in range(cells)]


def cells_for(n):
    return tuple("ep:%03d" % i for i in range(n))


def rows(cells, counts):
    out = []
    for position, (ref, count) in enumerate(zip(cells, counts)):
        for index in range(count):
            out.append({
                "draw_id": "h-%s-%d" % (ref, index),
                "created_at": NOW - 600,
                "chat_id": 1,
                "purpose": "memory_recall",
                "source": "quantum",
                "provider": "python-random",
                "batch_id": None,
                "value": float(index),
                "candidates_json": json.dumps(list(cells)),
                "pool_size": len(cells),
                "probability": None,
                "policy_version": "mca10a-v1",
                "selected_id": str(position),
                "fallback_reason": None,
                "config_version": "2.58.255",
            })
    return out


async def snapshot_for(name):
    path = os.path.join(HERE, "ui-%s.sqlite" % name)
    if os.path.exists(path):
        os.remove(path)
    db = DatabaseService(path)
    await db.initialize()
    try:
        store = mrs.RandomStore(db)
        service = mrs.RandomSourceService(db)
        cells = cells_for(10)
        if name == "ok_blind":
            await store.journal_many(rows(cells, spread(100, 10)))
        elif name == "ok_anomaly":
            counts = spread(500, 10)
            counts[0] = 0
            for index, extra in enumerate(spread(50, 9), start=1):
                counts[index] += extra
            await store.journal_many(rows(cells, counts))
        elif name == "insufficient_history":
            await store.journal_many(rows(cells, spread(40, 10)))
        elif name == "baseline_uncalibrated":
            await store.journal_many(rows(cells, spread(100, 10)))
        snap = await service.field_snapshot(include_refs=True, window_days=30)
        if name == "baseline_uncalibrated":
            snap["primary"] = mrs.classify_field(
                cells=list(cells), observed=dict(zip(cells, spread(100, 10))),
                sims=0)
        if name == "no_data":
            snap["primary"] = mrs.classify_field(cells=(), observed={})
        snap["scope"] = "global"
        snap["generated_at"] = NOW
        return snap
    finally:
        await db.close()


async def unavailable_block():
    """Real status assembly: the store raises -> field degrades to unavailable."""
    class _Broken:
        _db = None

        async def field_snapshot(self, **kwargs):
            raise RuntimeError("journal unreadable")

    block = await StatusService._field_block(
        _Broken(), chat_id=None, is_global_admin=True, chat_scope_allowed=True)
    return block


def payloads():
    out = {}
    for name in ("ok_blind", "ok_anomaly", "insufficient_history",
                 "baseline_uncalibrated", "no_data"):
        out[name] = asyncio.run(snapshot_for(name))
    out["unavailable"] = asyncio.run(unavailable_block())
    return out


MECH = {"last_check_ts": NOW - 1200, "next_due_ts": NOW + 3600,
        "next_due_in_seconds": 3600, "last_draw": {"source": "quantum"},
        "draws_quantum": 4,
        "honesty": {"headline": "квантовые значения получены",
                    "status_word_allowed": True},
        "publications": {"published": 1, "silent": 2, "deferred": 0,
                         "deliveries": 1, "silence_by_cause": {}},
        "evaluations": {"schedule": 4, "event": 1},
        "interval_histogram": [{"from": 0, "to": 30, "count": 3}],
        "candidates": [{"p": "0.25", "u": "0.412", "outcome": "silent",
                        "silence_cause": None, "trigger": "schedule",
                        "source": "quantum"}],
        "chats": 1}
VITALITY = {"enabled": True, "hours": 24,
            "quantum": {"enabled": True, "hours": 24,
                        "mechanisms": {"nostalgia": MECH, "initiative": MECH}}}
FUNNELS = {"available": True, "now_ts": NOW,
           "initiative": {"job": {"counters": {"observed": 4,
                                               "opportunities": 2,
                                               "intents_created": 1,
                                               "silent_decisions": 1,
                                               "react_decisions": 0,
                                               "sent": 0,
                                               "writer_unavailable": 0,
                                               "errors": 0}},
                          "events": {"24h": {}, "7d": {}}}}
INTENTS = {"state": "ok", "module": {"state_label": "инициатива активна",
                                     "top_block_reason": None,
                                     "heartbeat": {"enabled": True,
                                                   "registered": True,
                                                   "last_tick": {"ts": NOW - 60}},
                                     "funnel": {"producers_24h": 1,
                                                "intents_created_24h": 1,
                                                "due": 0,
                                                "decisions_24h": 1,
                                                "sent_24h": 0}},
           "top": [], "last_action": None, "last_skip": None}


def start_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), M._Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", default=os.path.join(HERE, "shots"))
    parser.add_argument("--out", default=os.path.join(HERE, "ui-result.json"))
    args = parser.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    field_payloads = payloads()
    httpd = start_server()
    base = "http://127.0.0.1:%d/web/index.html#/" % PORT
    result = {"states": {}, "console_errors": [], "shots": [], "ok": False,
              "payloads": field_payloads}

    from playwright.sync_api import sync_playwright

    def context(browser, width, height, field):
        ctx = browser.new_context(viewport={"width": width, "height": height},
                                  reduced_motion="reduce")
        ctx.add_init_script(M.TMA_STUB)
        status = copy.deepcopy(M.STATUS_STUB)
        status["random"] = {"enabled": True, "available": True,
                            "field": field}
        status["intents"] = copy.deepcopy(INTENTS)

        def handler(route):
            url = route.request.url.split("?")[0]
            if url.endswith("/api/memory/initiative-vitality"):
                body = json.dumps(VITALITY, ensure_ascii=False)
            elif url.endswith("/api/memory/intel-funnels"):
                body = json.dumps(FUNNELS, ensure_ascii=False)
            elif url.endswith("/api/status"):
                body = json.dumps(status, ensure_ascii=False)
            else:
                body = json.dumps(M._stub_for(url), ensure_ascii=False)
            route.fulfill(status=200, content_type="application/json",
                          body=body)
        ctx.route("**/api/**", handler)
        page = ctx.new_page()
        page.on("console", lambda m: result["console_errors"].append(
            m.text[:200]) if m.type == "error" else None)
        page.on("pageerror", lambda e: result["console_errors"].append(
            "pageerror: " + str(e)[:200]))
        page.on("dialog", lambda d: d.accept())
        return ctx, page

    expected = {"ok_blind": "ok_blind", "ok_anomaly": "ok_anomaly",
                "insufficient_history": "insufficient_history",
                "baseline_uncalibrated": "baseline_uncalibrated",
                "no_data": "no_data", "unavailable": "unavailable"}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width, height in ((1440, 900), (390, 844)):
                for name, field in field_payloads.items():
                    ctx, page = context(browser, width, height, field)
                    page.goto(base, wait_until="load")
                    page.wait_for_timeout(2200)
                    block = page.query_selector("[data-quantum-analytics]")
                    state = ""
                    text = ""
                    if block:
                        state = page.get_attribute(
                            "[data-quantum-field]",
                            "data-quantum-field-state") or ""
                        text = page.inner_text("[data-quantum-field]") or ""
                    shot = os.path.join(args.shots,
                                        "field-%s-%d.png" % (name, width))
                    if block:
                        block.screenshot(path=shot)
                        result["shots"].append(shot)
                    result["states"].setdefault(name, {})[str(width)] = {
                        "container": bool(block),
                        "ui_state": state,
                        "expected": expected[name],
                        "state_ok": state == expected[name],
                        "text": text.replace("\n", " | ")[:400],
                        "no_overflow": page.evaluate(
                            "document.documentElement.scrollWidth"
                            " <= window.innerWidth + 1"),
                        "mechanisms_kept": page.evaluate(
                            "document.querySelectorAll("
                            "'[data-quantum-analytics-mechanism]').length"),
                        "field_after_mechanisms": page.evaluate(
                            "(() => { const list = document.querySelectorAll("
                            "'[data-quantum-analytics-mechanism]');"
                            " const f = document.querySelector('[data-quantum-field]');"
                            " if (!list.length || !f) return null;"
                            " return !!(list[list.length - 1]"
                            ".compareDocumentPosition(f) & 4); })()"),
                    }
                    ctx.close()
            browser.close()
            result["ok"] = all(
                row["state_ok"] and row["no_overflow"] and row["container"]
                and row["field_after_mechanisms"]
                for states in result["states"].values()
                for row in states.values())
    finally:
        httpd.shutdown()
    json.dump(result, open(args.out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"ok": result["ok"],
                      "states": {k: {w: v["ui_state"] for w, v in states.items()}
                                 for k, states in result["states"].items()},
                      "console_errors": result["console_errors"][:5],
                      "shots": len(result["shots"])}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
