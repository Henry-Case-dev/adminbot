#!/usr/bin/env python3
"""Playwright Chromium rendered checks for LP-FINAL-UI-VISUAL-356-01.

Uses the real candidate app on the isolated local stand (stand.py); external
PG/Telegram/Stars/LLM boundaries simulated. Evidence tooling only.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
PNG_DIR = EVIDENCE / "png"
JSON_DIR = EVIDENCE / "json"
RAW_DIR = EVIDENCE / "raw"
CHECKS_DIR = EVIDENCE / "checks"
for _d in (PNG_DIR, JSON_DIR, RAW_DIR, CHECKS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48061").rstrip("/")
META_PATH = Path(os.environ.get(
    "STAND_META", "/tmp/opencode/lp-final-ui-visual-2.58.356/pw/meta.json"))
META = json.loads(META_PATH.read_text(encoding="utf-8"))
OWNER_ID = int(META["owner_id"])
BUYER_ID = int(META["buyer_id"])
CHATS = META["chats"]
CHAT_A = int(CHATS[0]["chat_id"])
CHAT_LONG = next(int(c["chat_id"]) for c in CHATS
                 if str(c["title"]).startswith("Очень длинное название"))
TITLE_LONG = next(str(c["title"]) for c in CHATS
                  if str(c["title"]).startswith("Очень длинное название"))
OWNER_INIT = META["init_data_owner"]
BUYER_INIT = META["init_data_buyer"]
WORKTREE = Path(META["worktree"])
KEY = "prompts.checkup_system_prompt"
AVATAR_PNG = RAW_DIR / "avatar-test.png"
AVATAR_PNG.write_bytes(base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="))

CHECKS: list[dict] = []
SHOTS: list[str] = []
CAPTURED: dict = {}
NETWORK: list[dict] = []
PAGE_ERRORS: list[dict] = []
CONSOLE_ERRORS: list[dict] = []


def sanitize(text: str) -> str:
    text = str(text or "")
    text = re.sub(r"(initData|hash|tgWebAppData)=[^&\"\s]+", r"\1=<redacted>", text)
    return text


def check(name: str, ok, detail=None) -> bool:
    ok = bool(ok)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:800]}", flush=True)
    return ok


def api_call(method: str, path: str, *, init=OWNER_INIT, chat_id=None,
             body=None, timeout=30):
    url = BASE + path
    headers = {"X-Telegram-Init-Data": init}
    if chat_id is not None:
        headers["X-Chat-Id"] = str(chat_id)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")[:300]}
        return exc.code, payload


def init_script(init: str, chat_id, *, global_scope=False) -> str:
    uid = OWNER_ID if init == OWNER_INIT else BUYER_ID
    script = (
        "try { sessionStorage.setItem('adminbot.initData', " + json.dumps(init) + "); "
        "sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: " + json.dumps(init) + "})); "
        "window.Telegram = { WebApp: { initData: " + json.dumps(init) + ", "
        "initDataUnsafe: {user: {id: " + str(uid) + "}}, "
        "ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, "
        "setHeaderColor(){}, setBackgroundColor(){}, enableClosingConfirmation(){}, "
        "disableVerticalSwipes(){}, isVersionAtLeast(){return true;}, themeParams:{}, "
        "colorScheme:'dark', viewportHeight: innerHeight, viewportStableHeight: innerHeight, "
        "BackButton:{show(){},hide(){},onClick(){},offClick(){}}, "
        "HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}} } }; ")
    if chat_id is not None and not global_scope:
        script += ("localStorage.setItem('adminbot.active_chat_id', "
                   + json.dumps(str(chat_id)) + "); ")
    else:
        script += "localStorage.removeItem('adminbot.active_chat_id'); "
    script += "} catch (e) {}"
    return script


def open_ctx(browser, *, init, chat_id, width, height, mobile=None,
             global_scope=False):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        timezone_id="Asia/Yekaterinburg",
        is_mobile=bool(mobile if mobile is not None else width < 500),
        has_touch=bool(mobile if mobile is not None else width < 500))
    ctx.add_init_script(init_script(init, chat_id, global_scope=global_scope))
    page = ctx.new_page()
    p_errors: list[str] = []
    c_errors: list[dict] = []
    requests: list[dict] = []
    bad_api: list[dict] = []
    page.on("pageerror", lambda e: p_errors.append(sanitize(str(e))[:800]))
    page.on("console", lambda m: c_errors.append({
        "type": m.type, "text": sanitize(m.text)[:500]})
        if m.type == "error" else None)
    page.on("request", lambda r: requests.append({
        "method": r.method,
        "path": r.url.replace(BASE, "").split("?")[0],
    }) if "/api/" in r.url else None)

    def _on_response(r):
        path = r.url.replace(BASE, "").split("?")[0]
        if "/api/" in r.url and r.status >= 400:
            bad_api.append({"status": r.status, "method": r.request.method,
                            "path": path})
        if r.status >= 400 or "/api/" in r.url:
            NETWORK.append({"driver": "playwright", "status": r.status,
                            "method": r.request.method, "path": path})
    page.on("response", _on_response)
    page._stand_requests = requests  # type: ignore[attr-defined]
    page._stand_bad_api = bad_api  # type: ignore[attr-defined]
    return ctx, page, p_errors, c_errors


def record_errors(label, p_errors, c_errors, allowable=()):
    for e in p_errors:
        PAGE_ERRORS.append({"label": label, "error": e})
    for e in c_errors:
        if any(tok in e["text"] for tok in allowable):
            continue
        CONSOLE_ERRORS.append({"label": label, **e})


def shot(page, name: str, full_page=True):
    path = PNG_DIR / f"pw-{name}.png"
    page.screenshot(path=str(path), full_page=full_page)
    rel = str(path.relative_to(EVIDENCE))
    if rel not in SHOTS:
        SHOTS.append(rel)
    return rel


def wait_app(page, timeout=30000):
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.accessChats "
        "&& window.__adminbotVm.accessChats.length > 0",
        timeout=timeout)
    page.wait_for_timeout(600)


def wait_shop(page, timeout=30000):
    page.wait_for_selector("[data-shop-products]", timeout=timeout)
    page.wait_for_selector("[data-shop-intro]", timeout=timeout)
    page.wait_for_timeout(400)


def open_prompt(page, key=KEY):
    route = page.evaluate("""(key) => {
      const vm = window.__adminbotVm;
      let found = null;
      for (const m of (vm.modules || [])) {
        const items = vm.workspacePromptItems(m) || [];
        const it = items.find((x) => x.key === key) || items.find((x) => x.stage === key);
        if (it) { found = {m, it}; break; }
      }
      if (!found) return {err: 'prompt key not found in modules', key};
      const slug = vm.routeSlugOf(found.m);
      const route = '#/ai/prompts/' + slug
        + (found.it.stage ? '/' + found.it.stage : '')
        + '/' + encodeURIComponent(found.it.key);
      vm.navigateTo(route);
      return {route, slug, key: found.it.key};
    }""", key)
    if route.get("err"):
        raise RuntimeError(str(route))
    page.wait_for_selector("[data-prompt-editor] [data-pv-key]", timeout=20000)
    page.wait_for_function("""(key) => {
        const card = document.querySelector('[data-prompt-editor] [data-pv-key]');
        const st = document.querySelector('[data-prompt-editor] [data-pv-state]');
        return card && card.getAttribute('data-pv-key') === key && st
          && !((st.textContent || '').includes('Проверяем состояние'));
      }""", arg=key, timeout=20000)
    page.wait_for_timeout(350)


def open_history(page):
    if page.locator("[data-pv-panel]").count() == 0:
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", timeout=15000)
        page.wait_for_timeout(500)


def close_history(page):
    if page.locator("[data-pv-panel]").count():
        page.locator("[data-pv-panel-close]").first.click()
        page.wait_for_selector("[data-pv-panel]", state="detached", timeout=8000)
        page.wait_for_timeout(200)


def seed_memory_fixture():
    now = int(time.time())
    body = {
        "log": [
            {"chat_id": CHAT_LONG, "run_at": now - 60, "kind": "skipped",
             "cluster_id": None, "tokens": 0, "status": "budget_skip"},
            {"chat_id": CHAT_A, "run_at": now - 120, "kind": "skipped",
             "cluster_id": 7, "tokens": 0, "status": "budget_skip"},
            {"chat_id": CHAT_A, "run_at": now - 180, "kind": "skipped",
             "cluster_id": None, "tokens": 0, "status": "gate_disabled"},
            {"chat_id": CHAT_A, "run_at": now - 240, "kind": "run",
             "cluster_id": None, "tokens": 0, "status": "ok"},
            {"chat_id": CHAT_A, "run_at": now - 300, "kind": "deep_skip",
             "cluster_id": None, "tokens": 0, "status": "budget_skip"},
        ],
        "nostalgia": [
            {"chat_id": CHAT_A, "ts": now - 60, "kind": "golden",
             "status": "sent", "meta": {"reason": "sent", "mode": "golden"}},
            {"chat_id": CHAT_A, "ts": now - 120, "kind": "year_back",
             "status": "skipped", "meta": {"reason": "unchanged",
                                            "mode": "year_back"}},
            {"chat_id": CHAT_LONG, "ts": now - 180, "kind": "none",
             "status": "budget_skip", "meta": {"reason": "gate_nostalgia"}},
        ],
    }
    st, out = api_call("POST", "/__stand__/memory_fixture", body=body)
    if st != 200:
        raise RuntimeError(f"memory fixture failed: {st} {out}")
    return out


JS_LAYOUT = r"""(selectors) => {
  const doc = document.documentElement;
  const out = {innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    horizontalOverflow: doc.scrollWidth - doc.clientWidth,
    offscreen: [], clipped: []};
  for (const sel of selectors) {
    document.querySelectorAll(sel).forEach((el) => {
      if (el.checkVisibility && !el.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})) return;
      if (el.closest('[aria-hidden="true"]')) return;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return;
      if (r.left < -1 || r.right > window.innerWidth + 1) {
        out.offscreen.push({selector: sel, text: (el.innerText||'').slice(0,70),
          left: Math.round(r.left), right: Math.round(r.right)});
      }
      if (el.scrollWidth > el.clientWidth + 1 && cs.overflowX !== 'visible') {
        out.clipped.push({selector: sel, text: (el.innerText||'').slice(0,70),
          scrollWidth: el.scrollWidth, clientWidth: el.clientWidth});
      }
    });
  }
  return out;
}"""


def main() -> int:
    # Identity + API-level contracts.
    hst, health = api_call("GET", "/__stand__/health")
    check("identity.health_200", hst == 200, health)
    check("identity.candidate_exact",
          health.get("candidate") == META.get("product_candidate"),
          {"health": health.get("candidate"), "meta": META.get("product_candidate")})
    check("identity.version_2_58_356", health.get("version") == "2.58.356",
          health.get("version"))
    check("identity.not_official",
          "NOT official Telegram" in (health.get("surface") or "")
          and "NOT production" in (health.get("surface") or ""),
          health.get("surface"))
    health_safe = {k: ("<redacted synthetic initData>" if "init_data" in k else v)
                   for k, v in health.items()}
    CAPTURED["health"] = health_safe

    seed_memory_fixture()

    st, dream_rows = api_call("GET", "/api/memory/dream/log?limit=20",
                              chat_id=CHAT_A)
    check("api.dream_log_200", st == 200 and isinstance(dream_rows, list),
          {"status": st, "body": dream_rows})
    if isinstance(dream_rows, list):
        legacy = next((r for r in dream_rows
                       if r.get("chat_id") == CHAT_LONG
                       and r.get("status") == "budget_skip"), None)
        budget = next((r for r in dream_rows
                       if r.get("chat_id") == CHAT_A
                       and r.get("kind") == "skipped"
                       and r.get("cluster_id") == 7), None)
        gate = next((r for r in dream_rows
                     if r.get("status") == "gate_disabled"), None)
        check("api.dream_log_legacy_origin",
              bool(legacy) and legacy.get("skip_origin") == "legacy_gate_skip"
              and legacy.get("status") == "budget_skip"
              and legacy.get("cluster_id") is None, legacy)
        check("api.dream_log_budget_origin",
              bool(budget) and budget.get("skip_origin") == "budget", budget)
        check("api.dream_log_gate_origin",
              bool(gate) and gate.get("skip_origin") == "gate_disabled", gate)
        CAPTURED["dream_log_rows"] = dream_rows

    # Admin/avatar API note stays human; asset_id contract remains internal.
    up_st, up = api_call(
        "POST", "/api/shop/admin/avatar/upload", init=OWNER_INIT,
        body={"filename": "api-avatar.png", "mime": "image/png",
              "data_base64": base64.b64encode(
                  AVATAR_PNG.read_bytes()).decode("ascii")})
    check("api.avatar_upload_200", up_st == 200 and up.get("ok") is True,
          {"status": up_st, "body": up})
    check("api.avatar_upload_human_note",
          "Изображение сохранено" in str(up.get("note") or "")
          and "asset_id" not in str(up.get("note") or "")
          and bool(str(up.get("asset_id") or "").startswith("avat_")),
          up)

    # Catalog labels are canonical on both owner/member server responses.
    for label, init in (("owner", OWNER_INIT), ("buyer", BUYER_INIT)):
        cst, catalog = api_call("GET", "/api/shop/catalog", init=init,
                                chat_id=CHAT_A)
        check(f"api.catalog_{label}_200", cst == 200, cst)
        blob = json.dumps(catalog, ensure_ascii=False)
        check(f"api.catalog_{label}_canonical_star",
              "★" in blob and "⭐" not in blob,
              {"has_star": "★" in blob, "has_legacy": "⭐" in blob})
        CAPTURED[f"catalog_{label}"] = catalog

    # Member admin endpoint stays denied over real server RBAC.
    mk_st, mk_body = api_call("GET", "/api/config/keys/status",
                              init=BUYER_INIT, chat_id=CHAT_A)
    check("api.member_keys_status_403", mk_st == 403,
          {"status": mk_st, "body": str(mk_body)[:200]})

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            # ── Ordinary member boot / member shop functions ──────────────
            for width, height in ((1280, 900), (390, 844)):
                vp = f"{width}x{height}"
                ctx, page, pe, ce = open_ctx(
                    browser, init=BUYER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_timeout(900)
                    reqs = list(page._stand_requests)
                    paths = [r["path"] for r in reqs]
                    check(f"member.{vp}.is_not_admin",
                          page.evaluate("() => window.__adminbotVm.isGlobalAdmin === false"),
                          page.evaluate("() => window.__adminbotVm.isGlobalAdmin"))
                    check(f"member.{vp}.no_admin_config_requests",
                          "/api/config/keys/status" not in paths
                          and "/api/config" not in paths, paths)
                    admin_only = [
                        "/api/analytics/viz/activity",
                        "/api/oversight/dossier_feed",
                        "/api/vision/state",
                        "/api/factcheck/temporal/runs",
                        "/api/persona/self-model",
                    ]
                    check(f"member.{vp}.no_admin_only_status_requests",
                          not any(p.startswith(a) for p in paths
                                  for a in admin_only), paths)
                    toasts = page.evaluate(
                        "() => (window.__adminbotVm.toasts || []).map(t => ({text: t.text, kind: t.kind}))")
                    body_text = page.locator("body").inner_text()
                    check(f"member.{vp}.no_false_access_toast",
                          not any("Доступ запрещ" in str(t.get("text") or "")
                                  or "Нет доступа" in str(t.get("text") or "")
                                  for t in toasts)
                          and "Доступ запрещён" not in body_text,
                          {"toasts": toasts, "body": body_text[:400]})
                    console_real = [e for e in ce
                                     if "Failed to load resource" not in e["text"]]
                    check(f"member.{vp}.no_console_errors",
                          not console_real, console_real[:5])
                    check(f"member.{vp}.no_bad_api_responses",
                          not page._stand_bad_api, page._stand_bad_api)
                    check(f"member.{vp}.no_page_errors", not pe, pe[:5])
                    shot(page, f"member-boot-{vp}")
                    page.evaluate("() => window.__adminbotVm.navigateTo('#/shop')")
                    wait_shop(page)
                    store_text = page.locator("[data-shop-shell]").inner_text() \
                        if page.locator("[data-shop-shell]").count() else body_text
                    shop_text = page.locator("body").inner_text()
                    check(f"member.{vp}.storefront_visible",
                          page.locator("[data-shop-products]").count() == 1
                          and page.locator("[data-shop-admin]").count() == 0,
                          {"products": page.locator("[data-shop-products]").count(),
                           "admin": page.locator("[data-shop-admin]").count()})
                    check(f"member.{vp}.storefront_canonical_star",
                          "★" in shop_text and "⭐" not in shop_text,
                          shop_text[:500])
                    page.locator('[data-shop-product="moderation"]').click()
                    page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                    page.wait_for_timeout(350)
                    modal_text = page.locator("[data-shop-checkout]").inner_text()
                    check(f"member.{vp}.checkout_paid_footer_kept",
                          "Telegram Stars" in modal_text
                          and "закрытие окна оплаты не считается покупкой" in modal_text
                          and "★" in modal_text and "⭐" not in modal_text,
                          modal_text[:700])
                    page.evaluate("""() => {
                      const e = document.querySelector('[data-shop-checkout] .shop-modal__body');
                      if (e) e.scrollTop = e.scrollHeight;
                    }""")
                    page.wait_for_timeout(150)
                    shot(page, f"member-checkout-{vp}")
                    check(f"member.{vp}.storefront_no_page_errors",
                          not pe, pe[:5])
                    record_errors(f"member.{vp}", pe, ce,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()

            # ── Owner web price/star surfaces + avatar admin flow ─────────
            for width, height in ((1440, 900), (390, 844)):
                vp = f"{width}x{height}"
                ctx, page, pe, ce = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                    wait_app(page)
                    wait_shop(page)
                    shop_text = page.locator("body").inner_text()
                    prices = page.evaluate(
                        "() => [...document.querySelectorAll('[data-shop-product] .shop-card__price')].map(e => (e.innerText||'').trim())")
                    check(f"owner.{vp}.storefront_canonical_star",
                          "★" in shop_text and "⭐" not in shop_text
                          and any("★" in p for p in prices),
                          {"prices": prices, "text": shop_text[:500]})
                    page.locator('[data-shop-product="moderation"]').click()
                    page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                    page.wait_for_timeout(350)
                    modal_text = page.locator("[data-shop-checkout]").inner_text()
                    check(f"owner.{vp}.checkout_star_canonical",
                          "★" in modal_text and "⭐" not in modal_text,
                          modal_text[:500])
                    check(f"owner.{vp}.checkout_free_footer_human",
                          "После запуска результат и статус появятся в разделе «Покупки»."
                          in modal_text
                          and "ответа сервера" not in modal_text,
                          modal_text[:700])
                    shot(page, f"owner-checkout-{vp}")
                    page.locator("[data-shop-checkout] .shop-modal__close").click()
                    page.wait_for_selector("[data-shop-checkout]",
                                           state="detached", timeout=8000)

                    # Admin avatar upload flow (upload -> saved state -> admin checkout).
                    page.locator("[data-shop-admin-open]").click()
                    page.wait_for_selector("[data-shop-admin]", timeout=20000)
                    page.wait_for_selector('[data-shop-admin-product="avatar"]',
                                           timeout=20000)
                    page.locator('[data-shop-admin-product="avatar"] button',
                                 has_text="Настроить").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           timeout=15000)
                    ed = page.locator("[data-shop-admin-editor]")
                    ed_text0 = ed.text_content() or ""
                    check(f"owner.{vp}.avatar_label_human",
                          "Изображение аватара" in ed_text0
                          and "Изображение для проверки" not in ed_text0,
                          ed_text0[:500])
                    page.locator("#shop-avatar-upload").set_input_files(
                        str(AVATAR_PNG))
                    page.wait_for_function("""() => {
                      const e = document.querySelector('[data-shop-admin-editor]');
                      return !!(e && (e.innerText || '').includes(
                        'Изображение загружено: avatar-test.png'));
                    }""", timeout=20000)
                    page.wait_for_timeout(200)
                    ed_text = ed.text_content() or ""
                    check(f"owner.{vp}.avatar_saved_state_human",
                          "Изображение загружено: avatar-test.png" in ed_text
                          and "avat_" not in ed_text and "asset_id" not in ed_text,
                          ed_text[:700])
                    page.locator("#shop-avatar-upload").scroll_into_view_if_needed()
                    page.wait_for_timeout(150)
                    shot(page, f"owner-avatar-upload-{vp}")
                    # Close editor (discard prompt if dirty) and open admin avatar checkout.
                    page.locator("[data-shop-admin-editor] .shop-modal__close").click()
                    page.wait_for_timeout(250)
                    if page.locator("[data-shop-admin-leave-discard]").count():
                        page.locator("[data-shop-admin-leave-discard]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=8000)
                    page.locator('[data-shop-admin-product="avatar"] '
                                 '[data-shop-admin-test]').click()
                    page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                    page.wait_for_timeout(350)
                    av_modal = page.locator("[data-shop-checkout]").inner_text()
                    check(f"owner.{vp}.avatar_checkout_flow_human",
                          "avatar-test.png" in av_modal
                          and "После запуска результат и статус появятся в разделе «Покупки»."
                          in av_modal
                          and "ответа сервера" not in av_modal
                          and "⭐" not in av_modal,
                          av_modal[:700])
                    check(f"owner.{vp}.avatar_preview_visible",
                          page.locator("[data-shop-avatar-preview]").count() == 1,
                          page.locator("[data-shop-avatar-preview]").count())
                    page.evaluate("""() => {
                      const e = document.querySelector('[data-shop-checkout] .shop-modal__body');
                      if (e) e.scrollTop = e.scrollHeight;
                    }""")
                    page.wait_for_timeout(150)
                    shot(page, f"owner-avatar-checkout-{vp}")
                    check(f"owner.{vp}.no_page_errors", not pe, pe[:5])
                    record_errors(f"owner.{vp}", pe, ce)
                finally:
                    ctx.close()

            # ── History panel header with long chat title ─────────────────
            for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
                vp = f"{width}x{height}"
                ctx, page, pe, ce = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_LONG,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    open_prompt(page, KEY)
                    open_history(page)
                    hm = page.evaluate(r"""(() => {
                      const p = document.querySelector('[data-pv-panel]');
                      const head = p.querySelector('.pv-panel__head');
                      const title = p.querySelector('.pv-panel__title');
                      const scope = p.querySelector('[data-pv-panel-scope]');
                      const close = p.querySelector('[data-pv-panel-close]');
                      const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect();
                        return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,
                          width:r.width,height:r.height}; };
                      return {
                        vw: window.innerWidth, vh: window.innerHeight,
                        panel: rect(p), head: rect(head), title: rect(title),
                        scope: rect(scope), close: rect(close),
                        titleText: title ? title.textContent.trim() : '',
                        scopeText: scope ? scope.textContent.trim() : '',
                        closeText: close ? close.textContent.trim() : '',
                        scopeClipped: scope ? (scope.scrollWidth > scope.clientWidth + 1) : false,
                        titleRectHeight: title ? title.getBoundingClientRect().height : 0,
                        closeVisible: !!(close && close.checkVisibility &&
                          close.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})),
                        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                      };
                    })()""")
                    p = hm["panel"]
                    c = hm["close"]
                    check(f"history.{vp}.panel_in_viewport",
                          bool(p) and p["left"] >= -1 and p["right"] <= width + 1
                          and p["top"] >= -1 and p["bottom"] <= height + 1,
                          p)
                    check(f"history.{vp}.close_visible_clickable",
                          bool(c) and hm["closeVisible"]
                          and "Закрыть" in hm["closeText"]
                          and c["width"] >= 36 and c["height"] >= 30
                          and c["left"] >= (p["left"] - 1)
                          and c["right"] <= (p["right"] + 1)
                          and c["left"] >= -1 and c["right"] <= width + 1,
                          {"close": c, "panel": p, "visible": hm["closeVisible"]})
                    check(f"history.{vp}.long_chat_title_present",
                          "Очень длинное название" in hm["scopeText"]
                          and bool(hm["scope"]),
                          hm["scopeText"])
                    check(f"history.{vp}.title_constrained",
                          hm["titleRectHeight"] <= 64 and hm["docOverflow"] <= 1,
                          {"height": hm["titleRectHeight"],
                           "overflow": hm["docOverflow"]})
                    shot(page, f"history-long-title-{vp}")
                    before = page.locator("[data-pv-panel]").count()
                    page.locator("[data-pv-panel-close]").click()
                    page.wait_for_timeout(300)
                    after = page.locator("[data-pv-panel]").count()
                    check(f"history.{vp}.close_click_closes",
                          before == 1 and after == 0, {"before": before, "after": after})
                    check(f"history.{vp}.no_page_errors", not pe, pe[:5])
                    record_errors(f"history.{vp}", pe, ce)
                finally:
                    ctx.close()

            # ── Sleep history: legacy skip label, filter, 320px overflow ──
            for width, height in ((1440, 900), (320, 640)):
                vp = f"{width}x{height}"
                ctx, page, pe, ce = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/modules/sleep/history",
                              wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_selector("#module-history-filter", timeout=15000)
                    page.wait_for_timeout(500)
                    hs = page.evaluate(r"""(() => {
                      const rows = [...document.querySelectorAll(
                        '[data-module-history-row], .module-history__row')].map(r => ({
                          text: (r.innerText || '').replace(/\s+/g,' ').trim(),
                          code: r.getAttribute('data-history-status') || '',
                        }));
                      const filter = document.querySelector('#module-history-filter');
                      const filterWrap = document.querySelector('.module-history__filter');
                      const card = document.querySelector('.module-history');
                      const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect();
                        return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,
                          width:r.width,height:r.height}; };
                      return {
                        rows, rowCount: rows.length,
                        filter: filter ? {value: filter.value,
                          options: [...filter.options].map(o => ({value:o.value, text:o.textContent.trim()})),
                          rect: rect(filter)} : null,
                        filterWrap: rect(filterWrap), card: rect(card),
                        vw: window.innerWidth,
                        docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                        bodyText: document.body.innerText,
                      };
                    })()""")
                    text = hs["bodyText"]
                    check(f"sleep.{vp}.legacy_skip_truthful",
                          "пропущено: сон был выключен (старая запись)" in text
                          and any("legacy_gate_skip" == r["code"] for r in hs["rows"]),
                          {"rows": hs["rows"], "options": hs["filter"]["options"] if hs["filter"] else None})
                    check(f"sleep.{vp}.real_budget_and_gate_labels",
                          "пропущено: дневной лимит" in text
                          and "сон выключен для этого чата" in text,
                          text[:900])
                    opts = hs["filter"]["options"] if hs["filter"] else []
                    check(f"sleep.{vp}.filter_human_labels",
                          any(o["value"] == "ok" and o["text"] == "успешно" for o in opts)
                          and any(o["value"] == "legacy_gate_skip"
                                  and "сон был выключен" in o["text"] for o in opts),
                          opts)
                    check(f"sleep.{vp}.history_rows_humanized",
                          "чат: " + TITLE_LONG in text
                          and str(CHAT_LONG) not in " ".join(r["text"] for r in hs["rows"])
                          and "пропуск" in " ".join(r["text"] for r in hs["rows"]),
                          {"rows": [r["text"] for r in hs["rows"]]})
                    check(f"sleep.{vp}.no_horizontal_overflow",
                          hs["docOverflow"] <= 1
                          and bool(hs["filter"])
                          and hs["filter"]["rect"]["left"] >= -1
                          and hs["filter"]["rect"]["right"] <= width + 1,
                          {"overflow": hs["docOverflow"], "filter": hs["filter"]["rect"] if hs["filter"] else None})
                    if width == 320:
                        check("sleep.320x640.filter_stacked",
                              hs["filterWrap"]["top"] <= hs["filter"]["rect"]["top"]
                              and hs["filter"]["rect"]["width"] <= hs["card"]["width"] + 1,
                              {"wrap": hs["filterWrap"], "select": hs["filter"]["rect"], "card": hs["card"]})
                    shot(page, f"sleep-history-{vp}")
                    page.locator("#module-history-filter").scroll_into_view_if_needed()
                    page.wait_for_timeout(150)
                    shot(page, f"sleep-history-{vp}-filter")
                    page.locator("[data-module-history-diagnostics] summary").click()
                    page.wait_for_timeout(200)
                    raw_text = page.locator("[data-module-history-diagnostics]").inner_text()
                    check(f"sleep.{vp}.raw_diagnostics_preserved",
                          "kind: skipped" in raw_text
                          and f"chat_id: {CHAT_LONG}" in raw_text
                          and "status: budget_skip" in raw_text
                          and "origin: legacy_gate_skip" in raw_text,
                          raw_text[:900])
                    if width == 1440:
                        shot(page, f"sleep-history-{vp}-raw")
                    # Filter by derived legacy origin narrows to the legacy row.
                    if any(o["value"] == "legacy_gate_skip" for o in opts):
                        page.select_option("#module-history-filter", "legacy_gate_skip")
                        page.wait_for_timeout(250)
                        rows_after = page.locator(
                            "[data-module-history-row], .module-history__row").count()
                        check(f"sleep.{vp}.filter_legacy_narrows",
                              rows_after == 1, rows_after)
                    check(f"sleep.{vp}.no_page_errors", not pe, pe[:5])
                    record_errors(f"sleep.{vp}", pe, ce)
                finally:
                    ctx.close()

            # ── Sleep / nostalgia workspace overview humanized log lines ──
            ctx, page, pe, ce = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_A,
                width=1440, height=900)
            try:
                page.goto(BASE + "/web/#/modules/sleep", wait_until="load",
                          timeout=60000)
                wait_app(page)
                page.wait_for_function("""() => {
                  const el = document.querySelector('[data-overview-history-now]');
                  return !!(el && (el.innerText || '').includes(
                    'пропущено: сон был выключен (старая запись)'));
                }""", timeout=20000)
                dnow = page.locator("[data-overview-history-now]").inner_text()
                check("overview.sleep.humanized_now",
                      "пропуск" in dnow
                      and "пропущено: сон был выключен (старая запись)" in dnow
                      and "чат: " + TITLE_LONG in dnow
                      and str(CHAT_LONG) not in dnow,
                      dnow[:900])
                shot(page, "sleep-overview-humanized")
                page.goto(BASE + "/web/#/modules/nostalgia/overview",
                          wait_until="load", timeout=60000)
                wait_app(page)
                page.wait_for_function("""() => {
                  const el = document.querySelector('[data-overview-history-now]');
                  return !!(el && (el.innerText || '').includes('отправлено'));
                }""", timeout=20000)
                nnow = page.locator("[data-overview-history-now]").inner_text()
                check("overview.nostalgia.humanized_now",
                      "золотое воспоминание" in nnow
                      and "отправлено" in nnow
                      and "sent" not in nnow and "golden" not in nnow
                      and str(CHAT_A) not in nnow,
                      nnow[:900])
                shot(page, "nostalgia-overview-humanized")
                check("overview.no_page_errors", not pe, pe[:5])
                record_errors("overview", pe, ce)
            finally:
                ctx.close()
        finally:
            browser.close()

    check("summary.no_page_errors", not PAGE_ERRORS, PAGE_ERRORS[:5])
    check("summary.no_console_errors", not CONSOLE_ERRORS, CONSOLE_ERRORS[:5])

    result = {
        "driver": "playwright-chromium (fresh local headless Chromium)",
        "base": BASE,
        "candidate": META.get("product_candidate"),
        "candidate_tree": META.get("product_candidate_tree"),
        "checks": CHECKS,
        "passed": sum(1 for c in CHECKS if c["ok"]),
        "failed": sum(1 for c in CHECKS if not c["ok"]),
        "screenshots": SHOTS,
        "page_errors": PAGE_ERRORS,
        "console_errors": CONSOLE_ERRORS,
        "network": NETWORK,
        "captured": CAPTURED,
    }
    (JSON_DIR / "playwright_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    lines = [f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}"
             + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:400]}")
             for c in CHECKS]
    lines.append(f"TOTAL={len(CHECKS)} PASS={result['passed']} FAIL={result['failed']}")
    (CHECKS_DIR / "playwright.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(f"PLAYWRIGHT_TOTAL={len(CHECKS)} PASS={result['passed']} FAIL={result['failed']}")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
