#!/usr/bin/env python3
"""Independent Browser Use rendered check: L1 admin copy at 320/390/1280.

This is the committed Browser Use driver the Reviewer asked for.  It is a
separate engine and profile from the Playwright run:

  * engine: ``browser-use`` 1.0.12 ``Browser('chromium')`` (browser-harness
    0.1.16, raw CDP) driving a headless system Chromium 156 in its own
    throw-away profile and its own browser-harness daemon;
  * input: real CDP mouse events at element centers and real key events
    (``fill_input``), not Playwright locators;
  * it reads the same isolated stand (``scripts/admin_stand.py``) through the
    real admin UI and the real ``/api/config`` handler, and uses the
    independent ``/__stand__/state`` oracle for persisted values.

No product file is modified.  Results/PNGs/logs are written under the
executor evidence directory; the run root is throw-away.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EXECUTOR_SESSION = "ses_d8b2e2959ffe1D9OWqbZ6k7g9c"
HERE = Path(__file__).resolve().parent
OUT = HERE.parent
META_PATH = Path(os.environ["LIMITS_EXEC_META"])
META = json.load(open(META_PATH, encoding="utf-8"))
BASE = os.environ.get("LIMITS_EXEC_BASE", "http://127.0.0.1:47842")
PROFILE = os.environ["LIMITS_EXEC_BU_PROFILE"]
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

STARTED_AT = datetime.now(timezone.utc).isoformat()
failures: list[str] = []
checks: dict = {}
H = None  # browser_harness.helpers, bound after the browser starts


def check(name: str, ok: bool, detail=None) -> None:
    checks[name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        failures.append(name)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def api_get(path: str) -> dict:
    req = urllib.request.Request(
        BASE + path, headers={"X-Telegram-Init-Data": INIT})
    with urllib.request.urlopen(req, timeout=15) as response:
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


# ── Browser Use / CDP interaction helpers ──────────────────────────────
def set_width(width: int, height: int) -> None:
    mobile = width <= 390
    H.cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
          deviceScaleFactor=1, mobile=mobile)
    H.cdp("Emulation.setTouchEmulationEnabled", enabled=mobile)


def ev(expression: str):
    """Evaluate a JS arrow-function source and call it in the current tab."""
    return H.js("(" + expression + ")()")


def open_fresh(width: int, height: int, url: str) -> str:
    target = H.new_tab("about:blank")
    set_width(width, height)
    H.cdp("Page.addScriptToEvaluateOnNewDocument", source=(
        "try{sessionStorage.setItem('adminbot.initData',"
        + json.dumps(INIT)
        + ");localStorage.removeItem('adminbot.active_chat_id');}catch(e){}"))
    goto(url)
    return target


def goto(url: str) -> None:
    H.goto_url(url)
    H.wait_for_load(timeout=30.0)
    H.wait(0.4)


def need_element(selector: str, timeout: float = 20.0,
                 visible: bool = True) -> None:
    if not H.wait_for_element(selector, timeout=timeout, visible=visible):
        raise RuntimeError("element not found: " + selector)


def click(selector: str) -> None:
    need_element(selector, visible=True)
    pos = H.js(
        "(()=>{const e=document.querySelector(%s);if(!e)return null;"
        "e.scrollIntoView({block:'center',behavior:'instant'});"
        "const r=e.getBoundingClientRect();"
        "return {x:r.left+r.width/2,y:r.top+r.height/2,w:r.width,h:r.height};})()"
        % json.dumps(selector))
    if not pos or not pos.get("w"):
        raise RuntimeError("element not clickable: " + selector)
    H.wait(0.2)
    H.click_at_xy(pos["x"], pos["y"])
    H.wait(0.3)


def open_direct_via_catalog() -> None:
    goto(BASE + "/web/#/modules")
    need_element('[data-focus-id="module-card:mod_direct"] [data-module-open]')
    click('[data-focus-id="module-card:mod_direct"] [data-module-open]')
    need_element("[data-workspace-tabs]")
    H.wait(0.4)


def open_models() -> None:
    click('[data-workspace-tab="models"]')
    need_element("[data-direct-l1-planner]")
    H.js("document.querySelector('[data-direct-l1-planner]')"
         ".scrollIntoView({block:'center',behavior:'instant'})")
    H.wait(0.25)


def open_limits() -> None:
    click('[data-workspace-tab="limits"]')
    need_element('[data-config-group="limits_direct_l1"]')
    state = H.js(
        "(()=>{const d=document.querySelector("
        "'[data-config-group=\"limits_direct_l1\"] details');"
        "return d?d.hasAttribute('open'):null;})()")
    if state is False:
        click('[data-config-group="limits_direct_l1"] details summary')
        H.wait(0.3)
    H.wait(0.2)


def screenshot(name: str) -> None:
    H.capture_screenshot(path=str(OUT / "png" / name))


def measure_card(prefix: str, expected: dict, *, filled: bool) -> dict:
    m = ev(JS_CARD)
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
        check(prefix + ".card.timeout_20s", "20 с" in text, {"text": text})
        check(prefix + ".card.max_output_32000", "32000" in text, {"text": text})
        check(prefix + ".card.context_128000", "128000" in text, {"text": text})
        check(prefix + ".card.timeout_row_20s",
              "Температура / таймаут" in text
              and "Авто (как у основного ответа) · 20 с" in text, {"text": text})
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


def measure_limits(prefix: str, expected: dict, *, filled: bool) -> dict:
    m = ev(JS_LIMITS)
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
            check(prefix + ".input.value:" + key,
                  inp["value"] == expected_value,
                  {"actual": inp["value"], "expected": expected_value})
            if not filled:
                check(prefix + ".input.visible:" + key, inp["visible"], inp)
    return m


def capture_limits(prefix: str) -> None:
    H.js("document.querySelector('[data-config-group=\"limits_direct_l1\"]')"
         ".scrollIntoView({block:'start',behavior:'instant'})")
    H.wait(0.3)
    screenshot(prefix + "-limits-top.png")
    H.js("document.querySelector("
         "'[data-cfg-key=\"limits.direct_l1_max_output_tokens\"]')"
         ".closest('.card').scrollIntoView({block:'center',behavior:'instant'})")
    H.wait(0.3)
    screenshot(prefix + "-limits.png")


async def run(expected: dict, result: dict) -> None:
    from browser_use import Browser

    os.environ["BH_OWNER"] = "limits-removal-executor-bu"
    os.environ["BH_TAB_MARKER"] = "0"
    browser = Browser(
        "chromium",
        headless=True,
        executable_path=os.environ.get("LIMITS_EXEC_CHROMIUM", "/usr/bin/chromium"),
        user_data_dir=PROFILE,
        keep_alive=True,
    )
    try:
        await browser.start()
        os.environ["BU_NAME"] = browser.name
        import browser_harness.helpers as helpers  # noqa: PLC0415
        global H
        H = helpers
        import importlib.metadata as im
        result["engine_identity"] = {
            "browser_use_version": im.version("browser-use"),
            "browser_harness_version": im.version("browser-harness"),
            "browser_name_daemon": browser.name,
            "chromium_version": H.cdp("Browser.getVersion").get("product"),
            "chromium_user_agent": H.cdp("Browser.getVersion").get("userAgent"),
            "chromium_executable": os.environ.get(
                "LIMITS_EXEC_CHROMIUM", "/usr/bin/chromium"),
            "profile": PROFILE,
            "platform": platform.platform(),
            "device_scale_factor": 1,
        }

        # ── 1. Empty state at all widths ────────────────────────────────
        for width, height in WIDTHS:
            tag = f"empty-{width}x{height}"
            open_fresh(width, height, BASE + "/web/#/modules")
            open_direct_via_catalog()
            open_models()
            H.wait(0.25)
            page_metrics = ev(JS_SCROLL)
            cardm = measure_card(f"{tag}.card", expected, filled=False)
            screenshot(f"bu-{tag}-models.png")
            open_limits()
            limm = measure_limits(f"{tag}.limits", expected, filled=False)
            capture_limits(f"bu-{tag}")
            result["widths"][tag] = {
                "viewport": page_metrics,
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
                    "details": (limm.get("details") or []),
                    "page": (limm.get("page") or {}),
                },
            }

        # ── 2. Fill via the real sticky-save panel (real user save) ─────
        open_fresh(1280, 800, BASE + "/web/#/modules")
        open_direct_via_catalog()
        open_limits()
        for key in LIMIT_KEYS:
            sel = f'[data-cfg-key="{key}"]'
            need_element(sel)
            click(sel)
            H.fill_input(sel, FILLED[key])
            H.wait(0.1)
        panel = H.js(
            "(()=>{const p=document.querySelector('[data-save-panel]');"
            "return p?p.innerText:null;})()")
        check("save.panel_visible", panel is not None, {"panel": panel})
        check("save.dirty_count_3", bool(panel) and "Изменено: 3" in panel,
              {"panel": panel})
        H.cdp("Network.enable")
        H.drain_events()  # clear stale events
        click('[data-save-action="save"]')
        saved = H.wait_for_element(".toast", timeout=20.0)
        H.wait(0.6)
        toasts = H.js(
            "(()=>[...document.querySelectorAll('.toast')]"
            ".map(t=>t.innerText))()")
        events = H.drain_events()
        req_by_id = {}
        net = []
        for e in events:
            method = e.get("method", "")
            p = e.get("params", {})
            if method == "Network.requestWillBeSent" and "/api/config" in p.get("request", {}).get("url", ""):
                rid = p.get("requestId")
                req_by_id[rid] = (p["request"].get("method"), p["request"].get("url"))
            elif method == "Network.responseReceived":
                rid = p.get("requestId")
                if rid in req_by_id:
                    net.append({
                        "method": req_by_id[rid][0],
                        "url": req_by_id[rid][1],
                        "status": p.get("response", {}).get("status"),
                    })
        check("save.toast_saved",
              any("Изменения сохранены (3)" in t for t in (toasts or [])),
              {"toasts": toasts, "element_found": saved})
        oracle = api_get("/__stand__/state")
        check("save.oracle_values",
              all(oracle["values"][k] == int(v) for k, v in FILLED.items()),
              {"values": oracle["values"]})
        result["save"] = {
            "toasts": toasts,
            "network_config": net,
            "oracle": oracle,
            "panel": panel,
            "note": "network list is best-effort CDP observation; the "
                    "persisted-value oracle and success toast are the checks",
        }

        # ── 3. Filled state + reload/reopen at all widths ──────────────
        for width, height in WIDTHS:
            tag = f"filled-{width}x{height}"
            open_fresh(width, height, BASE + "/web/#/modules/direct/limits")
            need_element("[data-workspace-tabs]")
            H.wait(1.0)
            open_limits()
            limm = measure_limits(f"{tag}.reload-limits", expected, filled=True)
            capture_limits(f"bu-{tag}-reload")
            open_models()
            cardm = measure_card(f"{tag}.reload-card", expected, filled=True)
            screenshot(f"bu-{tag}-models.png")

            # Reopen: leave the module and enter again through the catalog.
            open_direct_via_catalog()
            open_models()
            reopen_card = measure_card(f"{tag}.reopen-card", expected,
                                       filled=True)
            open_limits()
            reopen_limits = measure_limits(f"{tag}.reopen-limits", expected,
                                           filled=True)
            result["widths"].setdefault(tag, {})
            result["widths"][tag] = {
                "reload_card": cardm.get("text", ""),
                "reload_card_metrics": {
                    "card": (cardm.get("card") or {}),
                    "row": (cardm.get("row") or {}),
                    "value": (cardm.get("value") or {}),
                    "page": (cardm.get("page") or {}),
                },
                "reload_limits_inputs": (limm.get("inputs") or {}),
                "reopen_card": reopen_card.get("text", ""),
                "reopen_limits_inputs": (reopen_limits.get("inputs") or {}),
            }
    finally:
        try:
            await browser.stop()
        except Exception as exc:  # noqa: BLE001 - evidence best effort
            print("BROWSER_STOP_WARNING", exc)


def main() -> int:
    expected = server_expectations()
    (OUT / "json" / "expected-server.json").write_text(
        json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    result: dict = {
        "generated_at": STARTED_AT,
        "engine": "browser-use Browser('chromium') / browser-harness CDP",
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
        "checks_total": 0,
        "checks": checks,
        "failures": failures,
    }
    try:
        asyncio.run(run(expected, result))
    finally:
        result["checks"] = checks
        result["failures"] = failures
        result["checks_total"] = len(checks)
        result["screenshots"] = sorted(
            p.name for p in (OUT / "png").glob("bu-*.png"))
        result["screenshot_count"] = len(result["screenshots"])
        result["passed"] = not failures
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        (OUT / "json" / "browseruse-result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("BU_RESULT", "PASS" if not failures else "FAIL",
              "checks=%d failures=%d" % (len(checks), len(failures)))
        for name in failures:
            print("FAIL", name, checks[name].get("detail"))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
