#!/usr/bin/env python3
"""Playwright rendered check: L1 admin copy at 320/390/1280.

Evidence tooling only (non-authoring).  Drives the isolated stand built by
``scripts/admin_stand.py`` through the real admin UI:
Modules -> «Ответы в чате» (Direct) -> «Модели» card
``[data-direct-l1-planner]`` and «Лимиты» section
``Direct: планировщик (L1): лимиты``.

No product file is modified.  Results/PNGs go to the evidence directory.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
import urllib.request
from datetime import datetime, timezone
from importlib.metadata import version as _pkg_version
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
META_PATH = Path(os.environ["LIMITS_EXEC_META"])
META = json.load(open(META_PATH, encoding="utf-8"))
BASE = os.environ.get("LIMITS_EXEC_BASE", "http://127.0.0.1:47841")
EXECUTOR_SESSION = "ses_d8b2e2959ffe1D9OWqbZ6k7g9c"
STARTED_AT = datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
CHAT = str(META["chat_id"])
INIT = META["init_data_owner"]
WIDTHS = [(320, 568), (390, 844), (1280, 800)]
LIMIT_KEYS = (
    "limits.direct_l1_max_output_tokens",
    "limits.direct_l1_timeout_seconds",
    "limits.direct_l1_context_tokens",
)
FILLED = {
    "limits.direct_l1_max_output_tokens": "32000",
    "limits.direct_l1_timeout_seconds": "20",
    "limits.direct_l1_context_tokens": "128000",
}
COPIED = [
    "Транспортный таймаут модели",
    "Максимум выбранной модели",
    "По окну выбранной модели",
]
OLD = ["15 с", "512", "1600"]

failures: list[str] = []
checks: dict = {}


def check(name: str, ok: bool, detail=None) -> None:
    checks[name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        failures.append(name)


def api_get(path: str) -> dict:
    req = urllib.request.Request(
        BASE + path, headers={"X-Telegram-Init-Data": INIT})
    with urllib.request.urlopen(req) as response:
        return json.loads(response.read().decode())


def server_expectations() -> dict:
    data = api_get("/api/config")
    items = {i["key"]: i for i in data["items"]}
    groups = {g["id"]: g for g in data["groups"]}
    return {
        "desc": items["limits.direct_l1_max_output_tokens"]["description"],
        "group_title": groups["limits_direct_l1"]["title"],
        "group_description": groups["limits_direct_l1"]["description"],
        "values": {k: items[k]["value"] for k in LIMIT_KEYS},
    }


JS_SCROLL = """() => ({
  innerWidth: innerWidth,
  innerHeight: innerHeight,
  docScrollWidth: document.documentElement.scrollWidth,
  bodyScrollWidth: document.body.scrollWidth,
  docClientWidth: document.documentElement.clientWidth
})"""

JS_CARD = """() => {
  const card = document.querySelector('[data-direct-l1-planner]');
  if (!card) return {found: false};
  const rows = [...card.querySelectorAll('.pipe-node__row')];
  const row = rows.find(
    (r) => (r.innerText || '').includes('Бюджет ответа / контекст'));
  const val = row ? row.lastElementChild : null;
  const rect = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, top: r.top, right: r.right, bottom: r.bottom,
            width: r.width, height: r.height};
  };
  const size = (el) => el ? {
    scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
    scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
    rect: rect(el)
  } : null;
  return {
    found: true,
    text: card.innerText,
    card: size(card),
    row: row ? {text: row.innerText, ...size(row)} : null,
    value: val ? {text: val.innerText, ...size(val)} : null,
    rows: rows.map((r) => ({text: r.innerText, ...size(r)})),
    page: {
      innerWidth: innerWidth,
      docScrollWidth: document.documentElement.scrollWidth,
      bodyScrollWidth: document.body.scrollWidth
    }
  };
}"""

JS_LIMITS = """() => {
  const group = document.querySelector('[data-config-group="limits_direct_l1"]');
  const inp = document.querySelector(
    '[data-cfg-key="limits.direct_l1_max_output_tokens"]');
  if (!group || !inp) return {found: false};
  const card = inp.closest('.card');
  const description = [...card.querySelectorAll('div')].find(
    (d) => d.children.length === 0
      && (d.textContent || '').trim().startsWith(
        'Явный потолок ответа планировщика'));
  const size = (el) => el ? {
    scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
    scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
    rect: (() => {
      const r = el.getBoundingClientRect();
      return {left: r.left, top: r.top, right: r.right, bottom: r.bottom,
              width: r.width, height: r.height};
    })(),
    overflowX: getComputedStyle(el).overflowX,
    overflowY: getComputedStyle(el).overflowY
  } : null;
  const inputs = {};
  document.querySelectorAll('[data-cfg-key^="limits.direct_l1_"]').forEach(
    (el) => { inputs[el.getAttribute('data-cfg-key')] = {
      value: el.value, visible: !!(el.offsetWidth || el.offsetHeight),
      type: el.getAttribute('type')}; });
  const details = [...group.querySelectorAll('details')].map((d) => ({
    open: d.hasAttribute('open'),
    summary: (d.querySelector('summary') || {}).innerText || ''
  }));
  return {
    found: true,
    groupText: group.innerText,
    group: size(group),
    card: size(card),
    description: {
      text: description ? description.innerText : '',
      ...size(description)
    },
    inputs: inputs,
    details: details,
    page: {
      innerWidth: innerWidth,
      docScrollWidth: document.documentElement.scrollWidth,
      bodyScrollWidth: document.body.scrollWidth
    }
  };
}"""


def assert_ge(name, actual, expected):
    check(name, actual >= expected, {"actual": actual, "expected": expected})


def assert_le(name, actual, expected):
    check(name, actual <= expected, {"actual": actual, "expected": expected})


def no_page_overflow(prefix: str, m: dict) -> None:
    page = m.get("page") or m
    assert_le(prefix + ".page.docScrollWidth",
              page["docScrollWidth"], page["innerWidth"] + 1)
    assert_le(prefix + ".page.bodyScrollWidth",
              page["bodyScrollWidth"], page["innerWidth"] + 1)


def inside(name: str, inner_rect: dict, outer_rect: dict,
           tol: float = 1.0) -> None:
    check(name + ".left", inner_rect["left"] >= outer_rect["left"] - tol,
          {"inner": inner_rect, "outer": outer_rect})
    check(name + ".right", inner_rect["right"] <= outer_rect["right"] + tol,
          {"inner": inner_rect, "outer": outer_rect})


def open_direct(page, *, via_catalog: bool = True) -> None:
    if via_catalog:
        page.goto(BASE + "/web/#/modules", wait_until="load")
        page.wait_for_selector(
            '[data-focus-id="module-card:mod_direct"] [data-module-open]',
            timeout=20000)
        page.wait_for_function(
            "() => !!document.querySelector('[data-focus-id=\"module-card:mod_direct\"]')",
            timeout=20000)
        page.locator(
            '[data-focus-id="module-card:mod_direct"] [data-module-open]'
        ).first.click()
        page.wait_for_selector('[data-workspace-tabs]', timeout=20000)
        page.wait_for_timeout(400)
    else:
        page.goto(BASE + "/web/#/modules/direct", wait_until="load")
        page.wait_for_selector('[data-workspace-tabs]', timeout=20000)


def open_models(page) -> None:
    page.locator('[data-workspace-tab="models"]').first.click()
    page.wait_for_selector('[data-direct-l1-planner]', timeout=20000)
    page.locator("[data-direct-l1-planner]").scroll_into_view_if_needed()
    page.wait_for_timeout(250)


def open_limits(page) -> None:
    page.locator('[data-workspace-tab="limits"]').first.click()
    page.wait_for_selector(
        '[data-config-group="limits_direct_l1"]', timeout=20000)
    group = page.locator('[data-config-group="limits_direct_l1"]')
    details = group.locator("details")
    if details.count() and not details.first.get_attribute("open"):
        details.first.locator("summary").click()
        page.wait_for_timeout(250)
    page.wait_for_timeout(200)


def screenshot_limits_details(page, prefix: str) -> None:
    """Clean captures of the section header and each changed field card."""
    group = page.locator('[data-config-group="limits_direct_l1"]')
    group.evaluate(
        "(el) => el.scrollIntoView({block: 'start', behavior: 'instant'})")
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / "png" / f"pw-{prefix}-limits-top.png"))
    names = {
        "limits.direct_l1_max_output_tokens": "max-output",
        "limits.direct_l1_timeout_seconds": "timeout",
        "limits.direct_l1_context_tokens": "context",
    }
    for key, short in names.items():
        inp = page.locator(f'[data-cfg-key="{key}"]')
        if not inp.count():
            continue
        inp.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        card = inp.locator(
            'xpath=ancestor::div[contains(concat(" ", normalize-space(@class), " "), " card ")][1]')
        card.screenshot(
            path=str(OUT / "png" / f"pw-{prefix}-field-{short}-card.png"))


def measure_card(page, prefix: str, expected: dict, *, filled: bool) -> dict:
    m = page.evaluate(JS_CARD)
    check(prefix + ".card.found", bool(m.get("found")), m.get("found"))
    if not m.get("found"):
        return m
    text = m["text"]
    no_page_overflow(prefix, m)
    card = m["card"]
    assert_le(prefix + ".card.no_x_overflow",
              card["scrollWidth"], card["clientWidth"] + 1)
    inside(prefix + ".card.in_viewport", card["rect"],
           {"left": 0, "right": m["page"]["innerWidth"]})
    check(prefix + ".row.found", bool(m.get("row")), m.get("row"))
    row = m.get("row")
    if row:
        assert_le(prefix + ".row.no_x_overflow",
                  row["scrollWidth"], row["clientWidth"] + 1)
        if m.get("value"):
            inside(prefix + ".row.value_inside_row",
                   m["value"]["rect"], row["rect"])
            inside(prefix + ".row.value_inside_card",
                   m["value"]["rect"], card["rect"])
    if filled:
        check(prefix + ".card.timeout_20s", "20 с" in text,
              {"text": text})
        check(prefix + ".card.max_output_32000", "32000" in text,
              {"text": text})
        check(prefix + ".card.context_128000", "128000" in text,
              {"text": text})
        check(prefix + ".card.timeout_row_20s",
              "Температура / таймаут" in text
              and "Авто (как у основного ответа) · 20 с" in text,
              {"text": text})
        check(prefix + ".card.budget_row_values",
              "Бюджет ответа / контекст" in text
              and "32000 · 128000" in text, {"text": text})
    else:
        for copy in COPIED:
            check(prefix + ".card.copy:" + copy, copy in text, {"text": text})
        for old in OLD:
            check(prefix + ".card.no_old:" + old, old not in text, {"text": text})
        check(prefix + ".card.timeout_row",
              "Температура / таймаут" in text
              and "Транспортный таймаут модели" in text, {"text": text})
        check(prefix + ".card.budget_row",
              "Бюджет ответа / контекст" in text
              and "Максимум выбранной модели" in text
              and "По окну выбранной модели" in text, {"text": text})
    return m


def measure_limits(page, prefix: str, expected: dict, *,
                   filled: bool) -> dict:
    m = page.evaluate(JS_LIMITS)
    check(prefix + ".section.found", bool(m.get("found")), m.get("found"))
    if not m.get("found"):
        return m
    no_page_overflow(prefix, m)
    for keyname in ("group", "card"):
        node = m[keyname]
        assert_le(prefix + ".%s.no_x_overflow" % keyname,
                  node["scrollWidth"], node["clientWidth"] + 1)
        inside(prefix + ".%s.in_viewport" % keyname, node["rect"],
               {"left": 0, "right": m["page"]["innerWidth"]})
    desc = m["description"]
    check(prefix + ".section.title",
          expected["group_title"] in m["groupText"],
          {"expected": expected["group_title"], "text": m["groupText"]})
    check(prefix + ".description.exact", desc["text"] == expected["desc"],
          {"actual": desc["text"], "expected": expected["desc"]})
    assert_le(prefix + ".description.no_x_overflow",
              desc["scrollWidth"], desc["clientWidth"] + 1)
    assert_le(prefix + ".description.no_y_clip",
              desc["scrollHeight"], desc["clientHeight"] + 1)
    inside(prefix + ".description.inside_card", desc["rect"], m["card"]["rect"])
    check(prefix + ".description.not_ellipsis",
          "…" not in desc["text"] and "..." not in desc["text"],
          {"text": desc["text"]})
    for key in LIMIT_KEYS:
        inp = m["inputs"].get(key)
        check(prefix + ".input.present:" + key, inp is not None, inp)
        if inp:
            expected_value = FILLED[key] if filled else ""
            check(prefix + ".input.value:" + key, inp["value"] == expected_value,
                  {"actual": inp["value"], "expected": expected_value})
            if not filled:
                check(prefix + ".input.visible:" + key, inp["visible"], inp)
    return m


def page_for(browser, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=1,
                              is_mobile=width <= 390,
                              has_touch=width <= 390)
    page = ctx.new_page()
    page.add_init_script(
        "try{sessionStorage.setItem('adminbot.initData',"
        + json.dumps(INIT)
        + ");localStorage.removeItem('adminbot.active_chat_id');}catch(e){}")
    return ctx, page


def main() -> int:
    expected = server_expectations()
    (OUT / "json" / "expected-server.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    result: dict = {
        "generated_at": STARTED_AT,
        "engine": "Playwright (real Chromium, independent from Browser Use)",
        "executor_session": EXECUTOR_SESSION,
        "executor_role": META.get("executor_role"),
        "stand": META["head"],
        "stand_tree": META.get("tree"),
        "candidate_code_commit": META.get("candidate_code_commit"),
        "candidate_code_tree": META.get("candidate_code_tree"),
        "base_commit": META.get("base_commit"),
        "script": str(Path(__file__).name),
        "script_sha256": _sha256(Path(__file__)),
        "meta_path": str(META_PATH),
        "meta_sha256": _sha256(META_PATH),
        "argv": sys.argv,
        "widths": {},
        "expected": expected,
        "checks": checks,
        "failures": failures,
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        _ua_page = browser.new_page()
        _ua = _ua_page.evaluate("navigator.userAgent")
        _ua_page.close()
        result["engine_identity"] = {
            "playwright_version": _pkg_version("playwright"),
            "chromium_version": browser.version,
            "chromium_executable": pw.chromium.executable_path,
            "user_agent": _ua,
            "platform": platform.platform(),
            "device_scale_factor": 1,
        }
        # ── 1. Empty state at all widths ────────────────────────────────
        for width, height in WIDTHS:
            tag = f"empty-{width}x{height}"
            ctx, page = page_for(browser, width, height)
            net = []
            page.on("response", lambda r: net.append(
                [r.request.method, r.url, r.status])
                if "/api/config" in r.url else None)
            try:
                open_direct(page)
                open_models(page)
                page.wait_for_timeout(250)
                cardm = measure_card(page, f"{tag}.card", expected, filled=False)
                page.screenshot(path=str(OUT / "png" / f"pw-{tag}-models.png"))
                page.locator("[data-direct-l1-planner]").screenshot(
                    path=str(OUT / "png" / f"pw-{tag}-card.png"))
                open_limits(page)
                limm = measure_limits(page, f"{tag}.limits", expected,
                                      filled=False)
                screenshot_limits_details(page, tag)
                result["widths"][tag] = {
                    "card": cardm.get("text", ""),
                    "card_metrics": {
                        "card": (cardm.get("card") or {}),
                        "row": (cardm.get("row") or {}),
                        "value": (cardm.get("value") or {}),
                        "page": (cardm.get("page") or {}),
                    },
                    "limits": {
                        "groupText": (limm.get("groupText") or ""),
                        "description": (limm.get("description") or {}),
                        "inputs": (limm.get("inputs") or {}),
                        "page": (limm.get("page") or {}),
                    },
                    "network_config": net,
                }
            finally:
                ctx.close()

        # ── 2. Fill via the real sticky-save panel (one real user save) ──
        ctx, page = page_for(browser, 1280, 800)
        save_net = []
        page.on("response", lambda r: save_net.append(
            [r.request.method, r.url, r.status])
            if "/api/config" in r.url else None)
        try:
            open_direct(page)
            open_limits(page)
            for key in LIMIT_KEYS:
                loc = page.locator(f'[data-cfg-key="{key}"]')
                loc.scroll_into_view_if_needed()
                loc.click()
                loc.fill(FILLED[key])
                loc.press("Tab")
                page.wait_for_timeout(100)
            panel = page.locator("[data-save-panel]")
            check("save.panel_visible", panel.count() == 1 and
                  panel.first.is_visible(), {"count": panel.count()})
            check("save.dirty_count_3",
                  "Изменено: 3" in panel.first.inner_text(),
                  {"panel": panel.first.inner_text()})
            with page.expect_response(
                    lambda r: "/api/config" in r.url
                    and r.request.method == "POST", timeout=20000) as resp:
                page.locator('[data-save-action="save"]').first.click()
            check("save.http_200", resp.value.status == 200,
                  {"status": resp.value.status})
            body = resp.value.json()
            check("save.response_updated",
                  sorted(body.get("updated") or []) == sorted(LIMIT_KEYS),
                  {"body": body})
            page.wait_for_timeout(500)
            toasts = page.locator(".toast").all_inner_texts()
            check("save.toast_saved",
                  any("Изменения сохранены (3)" in t for t in toasts),
                  {"toasts": toasts})
            oracle = api_get("/__stand__/state")
            check("save.oracle_values",
                  all(oracle["values"][k] == int(v)
                      for k, v in FILLED.items()),
                  {"values": oracle["values"]})
            result["save"] = {
                "network": save_net,
                "response": body,
                "toasts": toasts,
                "oracle": oracle,
            }
        finally:
            ctx.close()

        # ── 3. Filled state + reload/reopen at all widths ───────────────
        for width, height in WIDTHS:
            tag = f"filled-{width}x{height}"
            ctx, page = page_for(browser, width, height)
            net = []
            page.on("response", lambda r: net.append(
                [r.request.method, r.url, r.status])
                if "/api/config" in r.url else None)
            try:
                # Reload: direct deep link keeps the tab; config is re-read.
                page.goto(BASE + "/web/#/modules/direct/limits",
                          wait_until="load")
                page.wait_for_selector('[data-workspace-tabs]', timeout=20000)
                page.wait_for_timeout(1200)
                open_limits(page)
                limm = measure_limits(page, f"{tag}.reload-limits", expected,
                                      filled=True)
                screenshot_limits_details(page, f"{tag}-reload")
                open_models(page)
                cardm = measure_card(page, f"{tag}.reload-card", expected,
                                     filled=True)
                page.screenshot(path=str(OUT / "png" / f"pw-{tag}-reload-models.png"))
                page.locator("[data-direct-l1-planner]").screenshot(
                    path=str(OUT / "png" / f"pw-{tag}-reload-card.png"))

                # Reopen: leave the module and enter again via the catalog.
                open_direct(page, via_catalog=True)
                open_models(page)
                reopen_card = measure_card(page, f"{tag}.reopen-card",
                                           expected, filled=True)
                page.locator("[data-direct-l1-planner]").screenshot(
                    path=str(OUT / "png" / f"pw-{tag}-reopen-card.png"))
                open_limits(page)
                reopen_limits = measure_limits(
                    page, f"{tag}.reopen-limits", expected, filled=True)
                page.locator(
                    '[data-config-group="limits_direct_l1"]').evaluate(
                        "(el) => {el.scrollIntoView({block: 'start'});"
                        "window.scrollBy(0, -70);}")
                page.wait_for_timeout(250)
                page.screenshot(
                    path=str(OUT / "png" / f"pw-{tag}-reopen-limits-top.png"))

                result["widths"][tag] = {
                    "reload_card": reopen_card.get("text", ""),
                    "reload_card_metrics": {
                        "card": (cardm.get("card") or {}),
                        "row": (cardm.get("row") or {}),
                        "value": (cardm.get("value") or {}),
                        "page": (cardm.get("page") or {}),
                    },
                    "reload_limits_inputs": (limm.get("inputs") or {}),
                    "reopen_limits_inputs": (reopen_limits.get("inputs") or {}),
                    "network_config": net,
                }
            finally:
                ctx.close()
        browser.close()

    result["checks"] = checks
    result["failures"] = failures
    result["passed"] = not failures
    (OUT / "json" / "playwright-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("PW_RESULT", "PASS" if not failures else "FAIL",
          "checks=%d failures=%d" % (len(checks), len(failures)))
    if failures:
        for name in failures:
            print("FAIL", name, checks[name].get("detail"))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
