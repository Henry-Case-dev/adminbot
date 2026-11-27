# -*- coding: utf-8 -*-
"""ACC-13 / MODEL-SWAP-01 / MODEL-SWAP-02 — live visual run on production UI.

Candidate under test: e3467ccb787709650af3f493a88861e60ac51684 (2.58.245).
Live instance: https://admin-bot.duckdns.org (2.58.257; candidate is an
ancestor, web/api/memory_agi.py is byte-identical and the embedding-swap
section of web/app.js / web/index.html is unchanged between the two SHAs).

Safety model (read-only):
* GET requests pass through to the real production backend;
* POST /api/config is captured and fulfilled locally (200) — the body is the
  exact payload the UI would send, but production never receives it;
* POST /api/memory/embedding-change/{start,cancel,resume} would be blocked
  with 409 and recorded; none is expected;
* the only external side effect is the MODEL-SWAP-02 dimension probe
  (POST .../probe), which is a single read-only embeddings call designed by
  the product flow; no config/model change is executed.

No secret is written to the evidence directory. initData is read from a
temporary file outside the repository.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://admin-bot.duckdns.org"
INIT_FILE = Path(r"C:\Users\main\AppData\Local\Temp\opencode\acc13-run\initdata.txt")
OUT = Path(__file__).resolve().parent
OLD_MODEL = "gemini-embedding-001"
NEW_MODEL = "text-embedding-3-small"
FAKE_URL = "https://acc13-readonly.invalid/v1"

INIT = INIT_FILE.read_text(encoding="utf-8").strip()
assert INIT, "initData unavailable"

NET_RE = re.compile(r"/api/(config$|memory/embedding-change)")


def relevant(url: str) -> bool:
    return bool(NET_RE.search(url.split("?")[0])) or "/api/memory/embedding-change" in url


def state(page):
    return page.evaluate(
        """async () => {
          const H = {'X-Telegram-Init-Data': sessionStorage.getItem('adminbot.initData') || ''};
          const out = {};
          for (const [k,u] of [['config','/api/config'],
                               ['change','/api/memory/embedding-change'],
                               ['emb','/api/memory/embeddings']]) {
            const r = await fetch(u, {headers: H});
            out[k + '_status'] = r.status;
            try { out[k] = await r.json(); } catch (e) { out[k] = null; }
          }
          return out;
        }"""
    )


def cfg_subset(st):
    items = {}
    for it in ((st.get("config") or {}).get("items") or []):
        k = it.get("key") or ""
        if k.startswith("models.embedding"):
            items[k] = it.get("value")
    return items


def compact(st):
    return {
        "statuses": {k: st.get(k + "_status") for k in ("config", "change", "emb")},
        "embedding_config": cfg_subset(st),
        "embedding_change": st.get("change"),
        "generation": ((st.get("emb") or {}).get("generation")),
        "compat": ((st.get("emb") or {}).get("compat")),
        "rebuild": ((st.get("emb") or {}).get("rebuild")),
    }


def visible(locator):
    for i in range(locator.count()):
        el = locator.nth(i)
        try:
            if el.is_visible():
                return el
        except Exception:
            pass
    return None


def wait_visible(page, selector, timeout=30000):
    page.wait_for_function(
        "sel => [...document.querySelectorAll(sel)].some("
        "el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length))",
        arg=selector, timeout=timeout)
    return visible(page.locator(selector))


def open_embeddings(page):
    page.goto(BASE + "/web/#/ai/llm", wait_until="load", timeout=60000)
    block = wait_visible(page, '[data-block="embeddings"]', 45000)
    assert block is not None, "embeddings block not visible"
    cfg = block.locator("[data-conn-configure]")
    if cfg.count():
        cfg.first.click()
    main = wait_visible(page, '[data-block="embeddings_main"]', 15000)
    assert main is not None, "embeddings_main not visible"
    return main


def field_row(main, label):
    row = visible(main.locator(".prov-row").filter(has_text=label))
    assert row is not None, f"row not visible: {label}"
    return row


def save(main):
    btn = visible(main.locator("button").filter(has_text="Сохранить"))
    assert btn is not None, "save button not visible"
    btn.click()


def run_viewport(context, width, height, tag, results):
    net = []
    console_errors = []
    page_errors = []
    intercepted_config_posts = []
    blocked_writes = []

    page = context.new_page()
    page.add_init_script(
        "try { sessionStorage.setItem('adminbot.initData', %s); } catch (e) {}"
        % json.dumps(INIT))
    page.set_viewport_size({"width": width, "height": height})

    def config_route(route):
        req = route.request
        if req.method == "POST":
            body = req.post_data or "{}"
            try:
                parsed = json.loads(body)
            except Exception:
                parsed = {"raw": body}
            intercepted_config_posts.append(parsed)
            keys = [i.get("key") for i in parsed.get("items", [])]
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"updated": keys}))
        else:
            route.continue_()

    def block_route(route):
        blocked_writes.append({"method": route.request.method,
                               "url": route.request.url,
                               "body": route.request.post_data})
        route.fulfill(status=409, content_type="application/json",
                      body=json.dumps({"detail": {"code": "acc13_readonly"}}))

    for pat in ("**/api/memory/embedding-change/start",
                "**/api/memory/embedding-change/cancel",
                "**/api/memory/embedding-change/resume"):
        page.route(pat, block_route)
    page.route("**/api/config", config_route)

    page.on("console", lambda m: console_errors.append(m.text)
            if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("request", lambda r: net.append(
        {"event": "request", "method": r.method, "url": r.url,
         "post": (r.post_data or None)}) if relevant(r.url) else None)
    page.on("response", lambda r: net.append(
        {"event": "response", "status": r.status, "url": r.url})
        if relevant(r.url) else None)

    out = {"viewport": {"width": width, "height": height}, "tag": tag}
    try:
        main = open_embeddings(page)
        before = state(page)
        out["before"] = compact(before)

        # ── MODEL-SWAP-01: provider/URL only, same model ──────────────────
        cfg_post_mark = len(intercepted_config_posts)
        net_mark = len(net)
        url_row = field_row(main, "Адрес сервера")
        url_input = url_row.locator("input")
        old_url = url_input.input_value()
        url_input.fill(FAKE_URL)
        page.wait_for_timeout(500)
        warn_before_save = 1 if visible(page.locator("[data-embed-swap-warning]")) else 0
        assert warn_before_save == 0, "warning appeared before save"
        page.screenshot(path=str(OUT / f"01-provider-only-edit-{tag}.png"),
                        full_page=True)
        save(main)
        page.wait_for_timeout(2500)
        new_posts = intercepted_config_posts[cfg_post_mark:]
        assert len(new_posts) == 1, f"expected 1 intercepted config POST, got {new_posts}"
        body = new_posts[0]
        keys = [i.get("key") for i in body.get("items", [])]
        assert "models.embedding_model_name" not in keys, keys
        assert "models.embedding_dim" not in keys, keys
        assert "models.embedding_base_url" in keys, keys
        assert visible(page.locator("[data-embed-swap-warning]")) is None
        scenario_net = net[net_mark:]
        assert not any("/embedding-change/preview" in (e.get("url") or "")
                       for e in scenario_net), scenario_net
        assert not any("/embedding-change/start" in (e.get("url") or "")
                       for e in scenario_net), scenario_net
        after1 = state(page)
        out["scenario_01"] = {
            "old_base_url": old_url,
            "typed_base_url": FAKE_URL,
            "warning_before_save": warn_before_save,
            "warning_after_save": 1 if visible(page.locator("[data-embed-swap-warning]")) else 0,
            "intercepted_config_post": body,
            "config_post_keys": keys,
            "preview_calls": 0,
            "start_calls": 0,
            "after": compact(after1),
        }
        out["scenario_01"]["config_unchanged"] = (
            cfg_subset(after1).get("models.embedding_model_name") == OLD_MODEL
            and str(cfg_subset(after1).get("models.embedding_dim")) == "3072"
            and str((after1.get("change") or {}).get("pending")) == "None")
        page.screenshot(path=str(OUT / f"01-provider-only-after-save-{tag}.png"),
                        full_page=True)

        # reload to discard the local draft (the real POST never reached prod)
        main = open_embeddings(page)
        before2 = state(page)
        out["before_02"] = compact(before2)

        # ── MODEL-SWAP-02: real model change (probe, no save) ─────────────
        cfg_post_mark = len(intercepted_config_posts)
        net_mark = len(net)
        model_row = field_row(main, "Модель")
        model_input = model_row.locator("input")
        old_model_field = model_input.input_value()
        model_input.fill(NEW_MODEL)
        save(main)
        warn = wait_visible(page, "[data-embed-swap-warning]", 45000)
        assert warn is not None, "warning panel not visible"
        models_text = visible(page.locator("[data-embed-swap-models]")).inner_text()
        reason_text = visible(page.locator("[data-embed-swap-reason]")).inner_text()
        probe_el = visible(page.locator("[data-embed-swap-probe]"))
        probe_text = probe_el.inner_text() if probe_el else None
        dim_input = page.locator("[data-embed-swap-dim-input]")
        confirm = visible(page.locator("[data-embed-swap-confirm]"))
        assert confirm is not None, "confirm button not visible"
        confirm_disabled = confirm.is_disabled()
        assert OLD_MODEL in models_text, models_text
        assert NEW_MODEL in models_text, models_text
        assert "3072" in models_text, models_text
        assert "1536" in (models_text + (probe_text or "")), (models_text, probe_text)
        assert visible(page.locator("[data-embed-swap-dim-input]")) is None, \
            "probe failed: manual dimension input appeared"
        assert confirm_disabled is False, "confirm unexpectedly disabled"
        assert len(intercepted_config_posts) == cfg_post_mark, \
            "config was posted before confirmation"
        scenario_net = net[net_mark:]
        assert any("/embedding-change/preview" in (e.get("url") or "")
                   for e in scenario_net), scenario_net
        assert any("/embedding-change/probe" in (e.get("url") or "")
                   for e in scenario_net), scenario_net
        assert not any("/embedding-change/start" in (e.get("url") or "")
                       for e in scenario_net), scenario_net
        s2_after = state(page)
        out["scenario_02"] = {
            "old_model_field": old_model_field,
            "typed_model": NEW_MODEL,
            "warning_models": models_text,
            "warning_reason": reason_text,
            "warning_probe": probe_text,
            "manual_dimension_input_present": False,
            "confirm_disabled": confirm_disabled,
            "config_posts_before_confirm": len(intercepted_config_posts) - cfg_post_mark,
            "preview_calls": sum(1 for e in scenario_net
                                 if "/embedding-change/preview" in (e.get("url") or "")
                                 and e.get("event") == "request"),
            "probe_calls": sum(1 for e in scenario_net
                               if "/embedding-change/probe" in (e.get("url") or "")
                               and e.get("event") == "request"),
            "start_calls": 0,
            "after": compact(s2_after),
            "config_unchanged": (
                cfg_subset(s2_after).get("models.embedding_model_name") == OLD_MODEL
                and str(cfg_subset(s2_after).get("models.embedding_dim")) == "3072"
                and str((s2_after.get("change") or {}).get("pending")) == "None"),
        }
        warn.screenshot(path=str(OUT / f"02-warning-panel-{tag}.png"))
        page.screenshot(path=str(OUT / f"02-model-change-warning-{tag}.png"),
                        full_page=True)

        # cancel the warning locally (no API call), ensure it disappears
        cancel_btn = visible(page.locator("[data-embed-swap-warn-cancel]"))
        assert cancel_btn is not None
        cancel_btn.click()
        page.wait_for_timeout(300)
        out["scenario_02"]["warning_after_cancel"] = \
            1 if visible(page.locator("[data-embed-swap-warning]")) else 0
        assert out["scenario_02"]["warning_after_cancel"] == 0
        page.screenshot(path=str(OUT / f"02-warning-cancelled-{tag}.png"),
                        full_page=True)

        overflow = page.evaluate(
            "() => ({doc: document.documentElement.scrollWidth,"
            " win: window.innerWidth})")
        out["overflow"] = overflow
        out["console_errors"] = console_errors
        out["page_errors"] = page_errors
        out["blocked_writes"] = blocked_writes
        out["intercepted_config_posts_total"] = len(intercepted_config_posts)
        out["net"] = [e for e in net if e.get("event") == "request"]
        results[tag] = out
    finally:
        page.close()


def main():
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        context = browser.contexts[0]
        try:
            run_viewport(context, 1440, 900, "1440", results)
            run_viewport(context, 390, 844, "390", results)
        finally:
            # NEVER browser.close(): over CDP it would close the user's Chrome.
            pass
    (OUT / "ui-live-run.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {tag: {
        "overflow": r["overflow"],
        "console_errors": r["console_errors"],
        "page_errors": r["page_errors"],
        "blocked_writes": r["blocked_writes"],
        "s01_config_unchanged": r["scenario_01"]["config_unchanged"],
        "s02_config_unchanged": r["scenario_02"]["config_unchanged"],
        "s02_confirm_disabled": r["scenario_02"]["confirm_disabled"],
    } for tag, r in results.items()}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
