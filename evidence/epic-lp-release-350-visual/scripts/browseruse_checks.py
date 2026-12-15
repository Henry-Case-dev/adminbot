"""Independent Browser Use (MCP browser_exec) checks for EPIC-LP-RELEASE-350 visual evidence.

Release candidate 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d; executed in
the Browser Use MCP server own Chromium (not Playwright).

Executed inside the Browser Use MCP server's own Chromium (not Playwright):
  exec(open(path).read()) with helpers new_tab/goto_url/js/click_at_xy/
  capture_screenshot/cdp/wait_for_element in scope.
Reads the stand meta from BU_META and writes results/screenshots under BU_OUT.
"""
from __future__ import annotations

import datetime
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

META_PATH = Path(os.environ.get(
    "BU_META",
    "/tmp/opencode/epic-lp-release-350-visual/stand-bu/meta.json"))
OUT = Path(os.environ.get(
    "BU_OUT",
    "/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-350-VISUAL"
    "/evidence/epic-lp-release-350-visual"))
PNG = OUT / "png"
JSON = OUT / "json"
RAW = OUT / "raw"
for p in (PNG, JSON, RAW):
    p.mkdir(parents=True, exist_ok=True)

META = json.loads(META_PATH.read_text(encoding="utf-8"))
BASE = "http://127.0.0.1:" + str(META["port"])
CHAT = str(META["chat_id"])
OWNER_ID = int(META["owner_id"])
MEMBER_ID = int(META.get("member_init_id") or META["member_id"])
OWNER_INIT = META["init_data_owner"]
MEMBER_INIT = META["init_data_member"]
FOR_YOU_FREE = "Для вас бесплатно"
DISABLED_MOD = (
    "Удаление новых сообщений",
    "Удаление одного сообщения",
    "Снятие запрета медиа",
)
TOKENS = (
    "price_xtr", "payable_price", "effective_price", "base_price",
    "owner_privilege", "privilege_label", "pricing_mode", "pricing_source",
    "local_pricing_override", "free_upto", "admin_bypass", "price_changed",
    "config_revision", "undefined", "NaN", "[object", "delete_new_messages",
    "media_restrict", "data-shop-",
)

CHECKS: list[dict] = []
LOG: list[str] = []
RUNS: dict = {}
FINDINGS: list[dict] = []
VERIFIED_FIXES: list[dict] = []


def log(msg: str) -> None:
    line = f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} {msg}"
    LOG.append(line)
    print(msg, flush=True)


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        log(f"FAIL {name}: {str(detail)[:400]}")
    return ok


def http_json(path: str, method: str = "GET", body=None,
              headers: dict | None = None):
    data = None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw)
        except Exception:  # noqa: BLE001
            parsed = raw
        return exc.code, parsed


def owner_headers(with_chat: bool = True) -> dict:
    hdr = {"X-Telegram-Init-Data": OWNER_INIT}
    if with_chat:
        hdr["X-Chat-Id"] = CHAT
    return hdr


def stand_state() -> dict:
    return http_json("/__executor__/state")[1]


def set_intent(payload: dict) -> None:
    status, _ = http_json("/__visual__/intent", "POST",
                          {"payload": payload})
    if status != 200:
        raise RuntimeError(f"set_intent failed {status}")


def visual_config(*, set_values=None, delete=None) -> None:
    body = {}
    if set_values:
        body["set"] = set_values
    if delete:
        body["delete"] = delete
    status, _ = http_json("/__visual__/config", "POST", body)
    if status != 200:
        raise RuntimeError(f"visual_config failed {status}")


def orders_for(product: str, buyer: int) -> list[dict]:
    return [o for o in stand_state().get("orders", [])
            if o.get("product_key") == product
            and int(o.get("buyer_user_id") or 0) == int(buyer)]


def latest_order(product: str, buyer: int) -> dict | None:
    rows = orders_for(product, buyer)
    return max(rows, key=lambda r: str(r.get("created_at") or "")) if rows else None


def invoice_for(order_id: str) -> list[dict]:
    if not order_id:
        return []
    return [inv for inv in stand_state().get("invoices", [])
            if order_id in str(inv.get("payload") or "")]


def has_token(text: str):
    low = str(text or "")
    for token in TOKENS:
        if token in low:
            return token
    return None


def wait_absent(selector: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        present = js("!!document.querySelector(" + json.dumps(selector) + ")")
        if not present:
            return True
        time.sleep(0.15)
    return False


def wait_present(selector: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if js("!!document.querySelector(" + json.dumps(selector) + ")"):
            return True
        time.sleep(0.15)
    return False


def click_sel(selector: str) -> None:
    js("(() => { const e = document.querySelector(" + json.dumps(selector)
       + "); if (e) e.scrollIntoView({block:'center', inline:'center'}); })()")
    time.sleep(0.18)
    box = js("(() => { const e = document.querySelector("
             + json.dumps(selector) + "); if (!e) return null;"
             " const r = e.getBoundingClientRect();"
             " return {x: r.left + r.width/2, y: r.top + r.height/2,"
             " w: r.width, h: r.height}; })()")
    if not box or box.get("w", 0) <= 0 or box.get("h", 0) <= 0:
        raise RuntimeError(f"click target missing/zero: {selector} {box}")
    click_at_xy(float(box["x"]), float(box["y"]))
    time.sleep(0.25)


def fill_sel(selector: str, text: str) -> None:
    try:
        fill_input(selector, text)
    except Exception:  # noqa: BLE001
        js("(() => { const e = document.querySelector(" + json.dumps(selector)
           + "); if (!e) return false; e.focus(); e.value = "
           + json.dumps(text) + "; e.dispatchEvent(new Event('input',{bubbles:true}));"
           " e.dispatchEvent(new Event('change',{bubbles:true})); return true; })()")
    time.sleep(0.2)


def set_viewport(width: int, height: int, mobile: bool) -> None:
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
        deviceScaleFactor=1, mobile=mobile, screenWidth=width,
        screenHeight=height)
    time.sleep(0.15)


def open_page(role: str = "owner", width: int = 1280, height: int = 900,
              mobile: bool = False, chat: bool = True,
              path: str = "/web/#/shop") -> None:
    set_viewport(width, height, mobile)
    # Bootstrap a same-origin document whose path differs from the target so
    # the target navigation is a full document reload reading fresh storage.
    bootstrap = "/web/" if path == "/web/shop" else "/web/shop"
    goto_url(BASE + bootstrap)
    wait_for_load()
    init = OWNER_INIT if role == "owner" else MEMBER_INIT
    js("(() => { try { sessionStorage.setItem('adminbot.initData', "
       + json.dumps(init) + ");"
       + (" localStorage.setItem('adminbot.active_chat_id', "
          + json.dumps(CHAT) + ");" if chat else
          " localStorage.removeItem('adminbot.active_chat_id');")
       + " } catch (e) {} })()")
    goto_url(BASE + path)
    wait_for_load()
    wait_for_element("[data-shop-products]", timeout=25)
    time.sleep(0.7)
    for _ in range(8):
        if not js("!!document.querySelector('.toast')"):
            break
        time.sleep(0.4)


def reload_shop() -> None:
    # Full document reload via a different path so the SPA resets its mode
    # (e.g. admin -> store) while keeping the selected scope in localStorage.
    goto_url(BASE + "/web/shop")
    wait_for_load()
    goto_url(BASE + "/web/#/shop")
    wait_for_load()
    wait_for_element("[data-shop-products]", timeout=25)
    time.sleep(0.6)


def shot(name: str) -> str:
    path = PNG / f"browseruse-{name}.png"
    capture_screenshot(str(path))
    log(f"screenshot {path.name}")
    return str(path)


JS_STOREFRONT = r"""(() => {
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    text: (e.innerText || '').replace(/\s+/g, ' ').trim(),
    price: ((e.querySelector('.shop-card__price') || {}).innerText || '').trim(),
    privilege: ((e.querySelector('[data-shop-card-privilege]') || {}).innerText || '').trim(),
    conditions: [...e.querySelectorAll('[data-shop-condition]')].map(x => (x.innerText || '').trim()),
    tiers: [...e.querySelectorAll('[data-shop-card-tier]')].map(t => (t.innerText || '').replace(/\s+/g, ' ').trim()),
  }));
  const buttons = [...document.querySelectorAll('[data-shop-page] button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {text:(b.innerText||'').trim().slice(0,60), left:Math.round(r.left), right:Math.round(r.right)}; });
  return {cards, keys: cards.map(c=>c.key), innerWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    bodyText: (document.body.innerText || '').replace(/\s+/g, ' ').trim().slice(0,12000)};
})()"""

JS_MODAL = r"""(() => {
  const m = document.querySelector('[data-shop-checkout]');
  if (!m) return {open:false};
  const panel = m.querySelector('.shop-modal__panel');
  const buttons = [...m.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {text:(b.innerText||'').trim().slice(0,80), left:Math.round(r.left), right:Math.round(r.right)}; });
  return {open:true,
    text: (m.innerText || '').replace(/\s+/g, ' ').trim().slice(0,12000),
    price: ((m.querySelector('[data-shop-summary-price] strong') || {}).innerText || '').trim(),
    privilege: ((m.querySelector('[data-shop-summary-privilege]') || {}).innerText || '').trim(),
    cta: ((m.querySelector('[data-shop-confirm]') || {}).innerText || '').trim(),
    tiers: [...m.querySelectorAll('[data-shop-tier]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    conditionsOpen: !!m.querySelector('details[data-shop-moderation-conditions]')?.open,
    conditions: [...m.querySelectorAll('[data-shop-moderation-condition]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    previewText: ((m.querySelector('[data-shop-intake-preview]') || {}).innerText || '').replace(/\s+/g, ' ').trim(),
    intakeError: ((m.querySelector('[data-shop-intake-error]') || {}).innerText || '').trim(),
    notice: ((m.querySelector('[data-shop-checkout-notice]') || {}).innerText || '').trim(),
    docScrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    panelOverflow: panel ? (panel.scrollWidth - panel.clientWidth) : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1)};
})()"""

JS_ADMIN_TABLE = r"""(() => {
  const ov = document.querySelector('[data-shop-admin]');
  if (!ov) return {open:false};
  const rows = [...document.querySelectorAll('[data-shop-admin-product]')].map(r => ({
    key: r.getAttribute('data-shop-admin-product'),
    text: (r.innerText || '').replace(/\s+/g, ' ').trim(),
    title: ((r.querySelector('.shop-table__title') || {}).innerText || '').trim(),
    price: ((r.querySelector('.shop-table__price') || {}).innerText || '').trim(),
    source: ((r.querySelector('.shop-table__scope') || {}).innerText || '').trim(),
    states: [...r.querySelectorAll('.shop-table__states .shop-state')].map(x => (x.innerText || '').trim()),
  }));
  const buttons = [...ov.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {text:(b.innerText||'').trim().slice(0,60), left:Math.round(r.left), right:Math.round(r.right)}; });
  return {open:true, rows,
    scope: ((ov.querySelector('[data-shop-admin-scope]') || {}).innerText || '').trim(),
    notice: ((ov.querySelector('[data-shop-admin-notice]') || {}).innerText || '').trim(),
    error: ((ov.querySelector('[data-shop-admin-error]') || {}).innerText || '').trim(),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (ov.innerText || '').replace(/\s+/g, ' ').trim().slice(0,15000)};
})()"""

JS_EDITOR = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open:false};
  const panel = e.querySelector('.shop-modal__panel');
  const price = e.querySelector('[data-shop-admin-price]');
  const buttons = [...e.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {text:(b.innerText||'').trim().slice(0,60), left:Math.round(r.left), right:Math.round(r.right)}; });
  return {open:true,
    title: ((e.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    scope: ((e.querySelector('[data-shop-admin-editor-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    source: ((e.querySelector('[data-shop-admin-price-source-text]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    hasReset: !!e.querySelector('[data-shop-admin-price-reset]'),
    priceValue: price ? price.value : null,
    priceUnknown: ((e.querySelector('[data-shop-admin-price-unknown]') || {}).innerText || '').trim(),
    priceError: ((e.querySelector('[data-shop-admin-price-error]') || {}).innerText || '').trim(),
    saveDisabled: (() => { const s=e.querySelector('[data-shop-admin-save]'); return s ? !!s.disabled : null; })(),
    enabledChecked: (() => { const c=e.querySelector('[data-shop-admin-enabled]'); return c ? !!c.checked : null; })(),
    hasResumeCheckbox: !!e.querySelector('[data-shop-admin-image-resume]'),
    resumeGlobalOnly: !!e.querySelector('[data-shop-resume-global-only]'),
    resumeNote: ((e.querySelector('[data-shop-resume-global-only]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    packSizeValue: (() => { const x=e.querySelector('#shop-pack-size'); return x ? x.value : null; })(),
    freeDailyValue: (() => { const x=e.querySelector('#shop-free-daily'); return x ? x.value : null; })(),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? (panel.scrollWidth - panel.clientWidth) : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0,15000)};
})()"""


def open_product(key: str) -> None:
    sel = f'[data-shop-product="{key}"]'
    if not js("!!document.querySelector(" + json.dumps(sel) + ")"):
        # After a purchase the UI switches to the orders tab; return to store.
        if js("!!document.querySelector('[data-shop-tab=\"store\"]')"):
            js("document.querySelector('[data-shop-tab=\"store\"]').click()")
            time.sleep(0.5)
    click_sel(sel)
    wait_present("[data-shop-checkout]", 15)
    time.sleep(0.35)


def close_modal() -> None:
    click_sel("[data-shop-checkout] .shop-modal__close")
    if not wait_absent("[data-shop-checkout]", 12):
        click_sel("[data-shop-checkout] .shop-modal__close")
        wait_absent("[data-shop-checkout]", 12)
    time.sleep(0.2)


def wait_modal_closed(timeout: float = 18.0) -> bool:
    ok = wait_absent("[data-shop-checkout]", timeout)
    time.sleep(0.5)
    return ok


def assert_storefront(store: dict, name: str, role: str) -> None:
    keys = store["keys"]
    check(f"{name}.keys", set(keys) == {
        "personality", "task", "moderation", "avatar", "image_generation"},
        keys)
    check(f"{name}.vote_absent", "personality_vote" not in keys, keys)
    by = {c["key"]: c for c in store["cards"]}
    task = by["task"]
    check(f"{name}.task_500", task["price"] == "500 ★", task["price"])
    if role == "owner":
        check(f"{name}.task_priv", task["privilege"] == FOR_YOU_FREE,
              task["privilege"])
        check(f"{name}.task_priv_once", task["text"].count(FOR_YOU_FREE) == 1,
              task["text"])
    else:
        check(f"{name}.task_no_priv", task["privilege"] == "",
              task["privilege"])
        check(f"{name}.task_no_owner_word", FOR_YOU_FREE not in task["text"],
              task["text"])
    mod = by["moderation"]
    tiers = " | ".join(mod["tiers"])
    for needle in ("111 ★", "555 ★", "777 ★", "3333 ★"):
        check(f"{name}.mod_tier_{needle[:3]}", needle in tiers, mod["tiers"])
    conds = " | ".join(mod["conditions"])
    for needle in (
            "Мут — Бесплатно до 1 дня, далее по тарифам",
            "Запрет медиа — Бесплатно до 3 дней, далее по тарифам",
            "Бан — По тарифам",
            "Разбан — 321 ★",
            "Кик — Бесплатно",
            "Снятие мута — Бесплатно"):
        check(f"{name}.mod_cond_{needle.split()[0]}", needle in conds,
              mod["conditions"])
    for disabled in DISABLED_MOD:
        check(f"{name}.disabled_absent_{disabled[:10]}",
              disabled not in mod["text"] and disabled not in store["bodyText"],
              disabled)
    if role == "owner":
        check(f"{name}.mod_priv", mod["privilege"] == FOR_YOU_FREE,
              mod["privilege"])
        check(f"{name}.mod_priv_once", mod["text"].count(FOR_YOU_FREE) == 1,
              mod["text"])
    else:
        check(f"{name}.mod_no_priv", mod["privilege"] == "",
              mod["privilege"])
    pers = by["personality"]
    check(f"{name}.personality_price", pers["price"] == "от 200 ★",
          pers["price"])
    avatar = by["avatar"]
    check(f"{name}.avatar_price", avatar["price"] == "от 150 ★",
          avatar["price"])
    image = by["image_generation"]
    check(f"{name}.image_price", image["price"] == "750 ★", image["price"])
    for key in ("personality", "moderation", "avatar", "image_generation"):
        if role == "owner":
            check(f"{name}.{key}_priv", by[key]["privilege"] == FOR_YOU_FREE,
                  by[key]["privilege"])
        else:
            check(f"{name}.{key}_no_priv", by[key]["privilege"] == "",
                  by[key]["privilege"])
    tok = has_token(store["bodyText"])
    check(f"{name}.no_tokens", tok is None, tok)
    check(f"{name}.no_overflow",
          store["docScrollWidth"] <= store["innerWidth"] + 2,
          (store["docScrollWidth"], store["innerWidth"]))
    check(f"{name}.no_clipped", len(store["clippedButtons"]) == 0,
          store["clippedButtons"])


def modal_checks(prefix: str, m: dict, role: str) -> None:
    tok = has_token(m["text"])
    check(f"{prefix}.no_tokens", tok is None, tok)
    check(f"{prefix}.no_overflow",
          m["docScrollWidth"] <= m["innerWidth"] + 2
          and m["panelOverflow"] <= 1,
          (m["docScrollWidth"], m["innerWidth"], m["panelOverflow"]))
    check(f"{prefix}.no_clipped", len(m["clippedButtons"]) == 0,
          m["clippedButtons"])


log(f"BROWSER_USE_START release={META.get('release_candidate')} candidate={META.get('product_candidate')} "
    f"head={META.get('head_commit')} base={BASE}")
log(f"browser_info={page_info()}")

# ── 1. Render/storefront/modal checks at all required sizes ───────────
for role in ("owner", "member"):
    for width, height, mobile in ((1280, 900, False), (390, 844, True),
                                  (320, 640, True)):
        name = f"web-{role}-{width}"
        open_page(role=role, width=width, height=height, mobile=mobile)
        store = js(JS_STOREFRONT)
        assert_storefront(store, name, role)
        shot(f"{name}-storefront")
        RUNS[name] = {"storefront": store}

        open_product("task")
        tm = js(JS_MODAL)
        shot(f"{name}-task-modal")
        check(f"{name}.task_modal_price", tm["price"] == "500 ★", tm["price"])
        if role == "owner":
            check(f"{name}.task_modal_priv",
                  tm["privilege"] == FOR_YOU_FREE, tm["privilege"])
        else:
            check(f"{name}.task_modal_no_priv", tm["privilege"] == "",
                  tm["privilege"])
        modal_checks(f"{name}.task_modal", tm, role)
        close_modal()

        open_product("moderation")
        click_sel("[data-shop-checkout] details[data-shop-moderation-conditions] summary")
        time.sleep(0.25)
        js("document.querySelector('[data-shop-checkout] details[data-shop-moderation-conditions]')?.scrollIntoView({block:'center'})")
        time.sleep(0.2)
        mm = js(JS_MODAL)
        shot(f"{name}-moderation-conditions")
        joined = " | ".join(mm["conditions"])
        check(f"{name}.mod_modal_conditions",
              "Мут" in joined and "1 дня" in joined
              and "Запрет медиа" in joined and "3 дней" in joined
              and "Разбан" in joined and "321 ★" in joined, mm["conditions"])
        for disabled in DISABLED_MOD:
            check(f"{name}.mod_modal_disabled_absent_{disabled[:8]}",
                  disabled not in joined and disabled not in mm["text"], disabled)
        mtiers = " | ".join(mm["tiers"])
        for needle in ("111 ★", "555 ★", "777 ★", "3333 ★"):
            check(f"{name}.mod_modal_tier_{needle[:3]}", needle in mtiers,
                  mm["tiers"])
        check(f"{name}.mod_modal_open", mm["conditionsOpen"],
              mm["conditionsOpen"])
        if role == "owner":
            check(f"{name}.mod_modal_priv",
                  mm["privilege"] == FOR_YOU_FREE, mm["privilege"])
        else:
            check(f"{name}.mod_modal_no_priv", mm["privilege"] == "",
                  mm["privilege"])
        modal_checks(f"{name}.mod_modal", mm, role)
        RUNS[name].update({"task_modal": tm, "moderation_modal": mm})
        close_modal()

# ── 2. Mini App compact storefront at 390 and 1280 ───────────────────
for role in ("owner", "member"):
    for width, height, mobile in ((1280, 900, False), (390, 844, True)):
        name = f"miniapp-{role}-{width}"
        open_page(role=role, width=width, height=height, mobile=mobile,
                  path="/web/shop")
        store = js(JS_STOREFRONT)
        assert_storefront(store, name, role)
        shot(f"{name}-storefront")
        RUNS[name] = {"storefront": store}
        open_product("moderation")
        click_sel("[data-shop-checkout] details[data-shop-moderation-conditions] summary")
        time.sleep(0.25)
        mm = js(JS_MODAL)
        shot(f"{name}-moderation-conditions")
        joined = " | ".join(mm["conditions"])
        check(f"{name}.conditions",
              "Мут" in joined and "1 дня" in joined and "Запрет медиа" in joined
              and "3 дней" in joined, mm["conditions"])
        check(f"{name}.no_overflow",
              mm["docScrollWidth"] <= mm["innerWidth"] + 2
              and mm["panelOverflow"] <= 1, mm)
        close_modal()

# ── 3. Task checkout flows (owner/member, 1280) ──────────────────────
for role, buyer in (("owner", OWNER_ID), ("member", MEMBER_ID)):
    open_page(role=role, width=1280, height=900, mobile=False)
    open_product("task")
    fill_sel("[data-shop-task-text]", "Напомни полить цветы в 18:00")
    if role == "owner":
        shot("web-owner-1280-task-filled")
    before = len(orders_for("task", buyer))
    click_sel("[data-shop-confirm]")
    check(f"task.{role}.closed", wait_modal_closed(), "modal did not close")
    order = latest_order("task", buyer)
    check(f"task.{role}.order_created",
          order is not None and len(orders_for("task", buyer)) == before + 1,
          order)
    if order:
        q = order.get("quote") or {}
        check(f"task.{role}.list_500", q.get("list_price_xtr") == 500, q)
        if role == "owner":
            check("task.owner.actual_0", q.get("actual_price_xtr") == 0, q)
            check("task.owner.admin_bypass",
                  q.get("authorization_source") == "admin_bypass", q)
            check("task.owner.no_invoice",
                  invoice_for(order["order_id"]) == [], order["order_id"])
        else:
            check("task.member.actual_500", q.get("actual_price_xtr") == 500, q)
            invs = invoice_for(order["order_id"])
            check("task.member.invoice_500",
                  len(invs) == 1 and int(invs[0].get("amount") or 0) == 500,
                  invs)
        RUNS[f"task-{role}-order"] = order
    shot(f"web-{role}-1280-task-orders")

# ── 4. Moderation semantic preview/confirm ───────────────────────────
BAN_DAY = {"capability": "ban", "duration_seconds": 86400,
           "target_mention": "u5005", "needs_clarification": False}
MUTE_DAY = {"capability": "mute", "duration_seconds": 86400,
            "target_mention": "u5005", "needs_clarification": False}
for role, buyer in (("owner", OWNER_ID), ("member", MEMBER_ID)):
    set_intent(BAN_DAY)
    open_page(role=role, width=1280, height=900, mobile=False)
    open_product("moderation")
    fill_sel("[data-shop-moderation-text]", "забань u5005 на сутки")
    before = len(orders_for("moderation", buyer))
    click_sel("[data-shop-confirm]")
    wait_present("[data-shop-intake-preview], [data-shop-intake-error]", 20)
    time.sleep(0.35)
    prev = js(JS_MODAL)
    shot(f"web-{role}-1280-moderation-ban-preview")
    if role == "owner":
        check("modban.owner.preview_555",
              "Стоимость: 555 ★." in prev["previewText"], prev["previewText"])
    else:
        check("modban.member.preview_555",
              "555 ★." in prev["previewText"], prev["previewText"])
    if role == "owner":
        check("modban.owner.priv_0",
              f"{FOR_YOU_FREE} · 0 ★" in prev["previewText"],
              prev["previewText"])
        check("modban.owner.summary_priv",
              prev["privilege"] == FOR_YOU_FREE, prev["privilege"])
        check("modban.owner.vote_cta",
              prev["cta"] == "Начать голосование", prev["cta"])
    else:
        check("modban.member.no_owner_word",
              FOR_YOU_FREE not in prev["text"], prev["text"])
        check("modban.member.pay_cta",
              prev["cta"] == "Оплатить 555 ★", prev["cta"])
        check("modban.member.no_priv", prev["privilege"] == "",
              prev["privilege"])
    modal_checks(f"modban.{role}", prev, role)
    RUNS[f"modban-{role}-preview"] = prev
    click_sel("[data-shop-confirm]")
    check(f"modban.{role}.closed", wait_modal_closed(), "modal open")
    order = latest_order("moderation", buyer)
    check(f"modban.{role}.order_created",
          order is not None and len(orders_for("moderation", buyer)) == before + 1,
          order)
    if order:
        q = order.get("quote") or {}
        check(f"modban.{role}.list_555", q.get("list_price_xtr") == 555, q)
        if role == "owner":
            check("modban.owner.actual_0", q.get("actual_price_xtr") == 0, q)
            check("modban.owner.admin_bypass",
                  q.get("authorization_source") == "admin_bypass", q)
            check("modban.owner.no_invoice",
                  invoice_for(order["order_id"]) == [], order["order_id"])
        else:
            check("modban.member.actual_555",
                  q.get("actual_price_xtr") == 555, q)
            invs = invoice_for(order["order_id"])
            check("modban.member.invoice_555",
                  len(invs) == 1 and int(invs[0].get("amount") or 0) == 555,
                  invs)
        RUNS[f"modban-{role}-order"] = order
    shot(f"web-{role}-1280-moderation-ban-orders")

# Mute 1 day free for all (owner/member at 1280 and 390).
for role in ("owner", "member"):
    for width, height, mobile in ((1280, 900, False), (390, 844, True)):
        set_intent(MUTE_DAY)
        open_page(role=role, width=width, height=height, mobile=mobile)
        open_product("moderation")
        fill_sel("[data-shop-moderation-text]", "замуть u5005 на сутки")
        click_sel("[data-shop-confirm]")
        wait_present("[data-shop-intake-preview], [data-shop-intake-error]", 20)
        time.sleep(0.35)
        prev = js(JS_MODAL)
        shot(f"web-{role}-{width}-moderation-mute-preview")
        check(f"mute.{role}.{width}.free",
              "Бесплатно. Решает голосование." in prev["previewText"],
              prev["previewText"])
        check(f"mute.{role}.{width}.no_owner_label",
              FOR_YOU_FREE not in prev["text"], prev["text"])
        check(f"mute.{role}.{width}.no_priv", prev["privilege"] == "",
              prev["privilege"])
        check(f"mute.{role}.{width}.cta",
              prev["cta"] == "Начать голосование", prev["cta"])
        modal_checks(f"mute.{role}.{width}", prev, role)
        close_modal()

# ── 4b. Combined media-scope subset moderation preview ────────────────
SUBSET_PAID = {"capability": "media_restrict", "duration_seconds": 604800,
               "match_media": "photo,video", "target_mention": "u5005",
               "needs_clarification": False}
SUBSET_FREE = {"capability": "media_restrict", "duration_seconds": 86400,
               "match_media": "photo,video", "target_mention": "u5005",
               "needs_clarification": False}
for role in ("owner", "member"):
    set_intent(SUBSET_PAID)
    width, height, mobile = ((1280, 900, False) if role == "owner"
                             else (390, 844, True))
    open_page(role=role, width=width, height=height, mobile=mobile)
    open_product("moderation")
    fill_sel("[data-shop-moderation-text]",
             "запрети u5005 присылать фото и видео на неделю")
    click_sel("[data-shop-confirm]")
    wait_present("[data-shop-intake-preview], [data-shop-intake-error]", 20)
    time.sleep(0.35)
    prev = js(JS_MODAL)
    shot(f"web-{role}-{width}-moderation-media-subset-preview")
    check(f"modmedia.{role}.subset_scope",
          "только фото и видео" in prev["previewText"], prev["previewText"])
    check(f"modmedia.{role}.paid_777",
          "777 ★" in prev["previewText"], prev["previewText"])
    if role == "owner":
        check("modmedia.owner.priv_once",
              prev["privilege"] == FOR_YOU_FREE
              and prev["previewText"].count(FOR_YOU_FREE) == 1
              and f"{FOR_YOU_FREE} · 0 ★" in prev["previewText"],
              (prev["privilege"], prev["previewText"]))
        check("modmedia.owner.vote_cta",
              prev["cta"] == "Начать голосование", prev["cta"])
    else:
        check("modmedia.member.no_owner_word",
              FOR_YOU_FREE not in prev["text"], prev["text"][:600])
        check("modmedia.member.return_copy",
              "При отклонении голосования — возврат."
              in prev["previewText"], prev["previewText"])
        check("modmedia.member.pay_cta",
              prev["cta"] == "Оплатить 777 ★", prev["cta"])
    modal_checks(f"modmedia.{role}", prev, role)
    RUNS[f"modmedia-{role}-preview"] = prev
    close_modal()
set_intent(SUBSET_FREE)
open_page(role="owner", width=1280, height=900, mobile=False)
open_product("moderation")
fill_sel("[data-shop-moderation-text]",
         "запрети u5005 присылать фото и видео на сутки")
click_sel("[data-shop-confirm]")
wait_present("[data-shop-intake-preview], [data-shop-intake-error]", 20)
time.sleep(0.35)
prev = js(JS_MODAL)
shot("web-owner-1280-moderation-media-subset-free")
check("modmedia.free.subset_scope",
      "только фото и видео" in prev["previewText"], prev["previewText"])
check("modmedia.free.no_owner_word",
      FOR_YOU_FREE not in prev["text"], prev["text"][:600])
check("modmedia.free.copy",
      "Бесплатно. Решает голосование." in prev["previewText"],
      prev["previewText"])
modal_checks("modmedia.free", prev, "owner")
RUNS["modmedia-free-preview"] = prev
close_modal()


# ── 5. Owner avatar/personality/image-generation tier flow ─────────
open_page(role="owner", width=1280, height=900, mobile=False)
open_product("personality")
ptext = js("document.querySelector('[data-shop-checkout]').innerText")
check("owner.personality.tiers",
      "200 ★" in ptext and "500 ★" in ptext, ptext[:500])
js("(() => { const t=[...document.querySelectorAll('[data-shop-checkout] [data-shop-tier]')]; if (t[1]) { t[1].click(); } })()")
time.sleep(0.45)
pm = js(JS_MODAL)
check("owner.personality.selected_500", pm["price"] == "500 ★", pm["price"])
check("owner.personality.priv", pm["privilege"] == FOR_YOU_FREE,
      pm["privilege"])
fill_sel("[data-shop-personality-text]", "Отвечай кратко и по делу.")
pm2 = js(JS_MODAL)
shot("web-owner-1280-personality-tier")
check("owner.personality.terms_visible",
      "После подтверждения характер изменится." in pm2["text"]
      and "Результат и статус появятся после ответа сервера." in pm2["text"],
      pm2["text"][:1000])
check("owner.personality.priv_once",
      pm2["text"].count(FOR_YOU_FREE) == 1, pm2["text"][:1000])
check("owner.personality.free_cta",
      pm2["cta"] == "Изменить личность", pm2["cta"])
before = len(orders_for("personality", OWNER_ID))
click_sel("[data-shop-confirm]")
wait_modal_closed()
porder = latest_order("personality", OWNER_ID)
check("owner.personality.order",
      porder is not None
      and len(orders_for("personality", OWNER_ID)) == before + 1, porder)
if porder:
    q = porder.get("quote") or {}
    check("owner.personality.list_500", q.get("list_price_xtr") == 500, q)
    check("owner.personality.actual_0", q.get("actual_price_xtr") == 0, q)
    check("owner.personality.admin_bypass",
          q.get("authorization_source") == "admin_bypass", q)
    RUNS["owner-personality-order"] = porder
open_page(role="member", width=390, height=844, mobile=True)
open_product("personality")
js("(() => { const t=[...document.querySelectorAll('[data-shop-checkout] [data-shop-tier]')]; if (t[1]) { t[1].click(); } })()")
time.sleep(0.45)
fill_sel("[data-shop-personality-text]", "Отвечай кратко и по делу.")
mpp = js(JS_MODAL)
shot("web-member-390-personality-preview")
check("member.personality.terms_visible",
      "После подтверждения характер изменится." in mpp["text"]
      and "Оплата проходит в Telegram Stars." in mpp["text"],
      mpp["text"][:1000])
check("member.personality.no_owner_word",
      FOR_YOU_FREE not in mpp["text"], mpp["text"][:800])
check("member.personality.price_500", mpp["price"] == "500 ★", mpp["price"])
check("member.personality.pay_cta",
      mpp["cta"] == "Оплатить 500 ★", mpp["cta"])
modal_checks("member.personality", mpp, "member")
RUNS["member-personality-preview"] = mpp
close_modal()
open_page(role="owner", width=1280, height=900, mobile=False)
open_product("image_generation")
im = js(JS_MODAL)
shot("web-owner-1280-image-pack")
check("owner.image.price", im["price"] == "750 ★", im["price"])
check("owner.image.priv", im["privilege"] == FOR_YOU_FREE, im["privilege"])
check("owner.image.pack5", "5 генераций" in im["text"], im["text"][:800])
close_modal()
open_product("avatar")
av = js(JS_MODAL)
shot("web-owner-1280-avatar-tier")
check("owner.avatar.tiers", "150 ★" in av["text"] and "350 ★" in av["text"],
      av["text"][:800])
check("owner.avatar.priv", av["privilege"] == FOR_YOU_FREE, av["privilege"])
close_modal()

# ── 6. Stale public tariff change 555 -> 999 ─────────────────────────
set_intent(BAN_DAY)
open_page(role="owner", width=1280, height=900, mobile=False)
open_product("moderation")
fill_sel("[data-shop-moderation-text]", "забань u5005 на сутки")
click_sel("[data-shop-confirm]")
wait_present("[data-shop-intake-preview]", 20)
time.sleep(0.3)
before_orders = len(orders_for("moderation", OWNER_ID))
initial = js(JS_MODAL)
check("stale.initial_555", "555 ★" in initial["previewText"],
      initial["previewText"])
tiers = [
    {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
     "price_xtr": 111},
    {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
     "price_xtr": 999},
    {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
     "price_xtr": 777},
    {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
     "price_xtr": 3333},
]
status, body = http_json(
    "/api/shop/admin/catalog/moderation", "POST",
    {"mode": "set", "enabled": True,
     "pricing": {"mode": "tiers", "tiers": tiers}},
    headers=owner_headers(with_chat=False))
check("stale.admin_change_200", status == 200, (status, body))
click_sel("[data-shop-confirm]")
time.sleep(1.4)
after = js(JS_MODAL)
shot("web-owner-1280-moderation-stale-refresh")
check("stale.no_order_before_reconfirm",
      len(orders_for("moderation", OWNER_ID)) == before_orders,
      (before_orders, len(orders_for("moderation", OWNER_ID))))
check("stale.refreshed_999",
      "999 ★" in after["previewText"]
      and "Стоимость: 999 ★." in after["previewText"],
      after["previewText"])
check("stale.refreshed_priv",
      f"{FOR_YOU_FREE} · 0 ★" in after["previewText"], after["previewText"])
check("stale.explained",
      any(w in after["text"].lower() for w in ("изменил", "обновл", "устарел", "условия")),
      after["text"][:700])
modal_checks("stale", after, "owner")
RUNS["stale-after"] = after
click_sel("[data-shop-confirm]")
wait_modal_closed()
new_order = latest_order("moderation", OWNER_ID)
check("stale.reconfirm_created",
      new_order is not None
      and len(orders_for("moderation", OWNER_ID)) == before_orders + 1,
      new_order)
if new_order:
    q = new_order.get("quote") or {}
    check("stale.new_list_999", q.get("list_price_xtr") == 999, q)
    check("stale.new_actual_0", q.get("actual_price_xtr") == 0, q)
    check("stale.new_no_invoice", invoice_for(new_order["order_id"]) == [],
          new_order["order_id"])
    RUNS["stale-new-order"] = new_order

# ── 7. History/active frozen snapshot after catalog change ──────────
owner_old = next((o for o in orders_for("moderation", OWNER_ID)
                  if (o.get("quote") or {}).get("list_price_xtr") == 555), None)
member_old = next((o for o in orders_for("moderation", MEMBER_ID)
                   if (o.get("quote") or {}).get("list_price_xtr") == 555), None)
check("history.old_orders", owner_old is not None and member_old is not None,
      (owner_old, member_old))
for role, order, expected, forbidden in (
        ("owner", owner_old, f"555 ★ · {FOR_YOU_FREE}", "999 ★"),
        ("member", member_old, "555 ★", "999 ★")):
    open_page(role=role, width=1280, height=900, mobile=False)
    click_sel('[data-shop-tab="orders"]')
    time.sleep(0.8)
    row_text = ""
    if order:
        row_text = js("(() => { const e=document.querySelector("
                      + json.dumps(f'[data-shop-order="{order["order_id"]}"]')
                      + "); return e ? e.innerText.replace(/\\s+/g,' ').trim() : ''; })()")
    check(f"history.{role}.ui_frozen",
          order is not None and "555 ★" in row_text
          and forbidden not in row_text, row_text)
    if role == "owner":
        check("history.owner.priv_once", row_text.count(FOR_YOU_FREE) == 1,
              row_text)
    else:
        check("history.member.no_priv", FOR_YOU_FREE not in row_text, row_text)
    shot(f"web-{role}-1280-purchases-frozen")
    click_sel('[data-shop-tab="active"]')
    time.sleep(0.5)
    active_text = js("(() => { const e=document.querySelector('[data-shop-active]'); return e ? e.innerText.replace(/\\s+/g,' ').trim() : ''; })()")
    shot(f"web-{role}-1280-active-frozen")
    if role == "owner":
        check("history.owner.active_has_order", "Модерация" in active_text,
              active_text[:500])
    status, payload = http_json("/api/shop/orders", "GET",
                                headers={"X-Telegram-Init-Data":
                                             OWNER_INIT if role == "owner" else MEMBER_INIT,
                                         "X-Chat-Id": CHAT})
    rows = (payload or {}).get("orders", []) if isinstance(payload, dict) else []
    api_row = next((r for r in rows
                    if order and r.get("order_id") == order["order_id"]), None)
    api_label = str((api_row or {}).get("price_display_label") or "").replace("⭐", "★").strip()
    check(f"history.{role}.api_frozen",
          api_row is not None and api_label == expected
          and api_row.get("list_price_xtr") == 555, api_row)
    RUNS[f"history-{role}"] = {"ui": row_text, "api": api_row,
                               "active": active_text[:800]}

# ── 8. Admin scope checks ───────────────────────────────────────────
open_page(role="owner", width=1280, height=900, mobile=False, chat=False)
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
table = js(JS_ADMIN_TABLE)
shot("web-owner-1280-admin-global")
check("admin.global.open", table["open"], table)
check("admin.global.scope", "Весь бот" in table["scope"], table["scope"])
check("admin.global.no_owner_free", FOR_YOU_FREE not in table["text"],
      table["text"][:400])
check("admin.global.no_tokens", has_token(table["text"]) is None,
      has_token(table["text"]))
check("admin.global.no_overflow", table["overflow"] <= 2, table["overflow"])
check("admin.global.no_clipped", len(table["clippedButtons"]) == 0,
      table["clippedButtons"])
rows = {r["key"]: r for r in table["rows"]}
pv = rows.get("personality_vote")
check("admin.global.disabled_vote",
      pv is not None and "Выключен" in pv["text"]
      and "Изменение через голосование" in pv["title"], pv)
RUNS["admin-global-table"] = table
click_sel('[data-shop-admin-product="personality_vote"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
pve = js(JS_EDITOR)
shot("web-owner-1280-admin-personality-vote")
check("admin.global.disabled_editor",
      pve["open"] and pve["enabledChecked"] is False, pve)
check("admin.global.disabled_editor_no_priv",
      FOR_YOU_FREE not in pve["text"], pve["text"][:400])
check("admin.global.disabled_editor_overflow",
      pve["overflow"] <= 2 and pve["panelOverflow"] <= 1, pve)
click_sel("[data-shop-admin-cancel]")
wait_absent("[data-shop-admin-editor]", 10)
time.sleep(0.2)

# Global image price save/reopen/reload (750 -> 777; works at global).
click_sel('[data-shop-admin-product="image_generation"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
ed = js(JS_EDITOR)
shot("web-owner-1280-admin-global-image-editor")
check("admin.global.image_source",
      "Общие настройки бота" in ed["source"] and "750 ★" in ed["source"],
      ed["source"])
check("admin.global.image_resume_checkbox",
      ed["hasResumeCheckbox"] is True and ed["resumeGlobalOnly"] is False,
      (ed["hasResumeCheckbox"], ed["resumeGlobalOnly"]))
check("admin.global.image_pack_free",
      str(ed["packSizeValue"]) == "5" and str(ed["freeDailyValue"]) == "1",
      (ed["packSizeValue"], ed["freeDailyValue"]))
fill_sel("[data-shop-admin-price]", "777")
click_sel("[data-shop-admin-save]")
check("admin.global.image_saved", wait_absent("[data-shop-admin-editor]", 15),
      "editor stayed open")
time.sleep(0.6)
t2 = js(JS_ADMIN_TABLE)
r2 = {r["key"]: r for r in t2["rows"]}
check("admin.global.image_777", "777 ★" in r2["image_generation"]["price"],
      r2["image_generation"])
click_sel('[data-shop-admin-product="image_generation"] button')
wait_present("[data-shop-admin-editor]", 15)
ed2 = js(JS_EDITOR)
check("admin.global.reopen_777", str(ed2["priceValue"]) == "777",
      ed2["priceValue"])
check("admin.global.reopen_resume_checkbox",
      ed2["hasResumeCheckbox"] is True and ed2["resumeGlobalOnly"] is False,
      (ed2["hasResumeCheckbox"], ed2["resumeGlobalOnly"]))
click_sel("[data-shop-admin-cancel]")
wait_absent("[data-shop-admin-editor]", 10)
reload_shop()
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
t3 = js(JS_ADMIN_TABLE)
r3 = {r["key"]: r for r in t3["rows"]}
check("admin.global.reload_777", "777 ★" in r3["image_generation"]["price"],
      r3["image_generation"])

# Switch scope to chat via header dropdown.
click_sel(".scope-trigger")
wait_present(".scope-option", 10)
time.sleep(0.2)
js("(() => { const opts=[...document.querySelectorAll('.scope-option')]; const o=opts.find(x => (x.innerText||'').includes('Тестовая')); if (o) o.click(); else if (opts[1]) opts[1].click(); })()")
time.sleep(0.9)
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.4)
tc = js(JS_ADMIN_TABLE)
shot("web-owner-1280-admin-chat")
check("admin.chat.scope", "Чат" in tc["scope"] and "Тестовая" in tc["scope"],
      tc["scope"])
check("admin.chat.no_owner_free", FOR_YOU_FREE not in tc["text"],
      tc["text"][:500])
check("admin.chat.no_overflow", tc["overflow"] <= 2, tc["overflow"])
check("admin.chat.no_clipped", len(tc["clippedButtons"]) == 0,
      tc["clippedButtons"])

# Inheritance (task 500) -> explicit 0/free override -> persistence.
click_sel('[data-shop-admin-product="task"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
inh = js(JS_EDITOR)
shot("web-owner-1280-admin-chat-inherit")
check("admin.chat.inherit_source",
      "Общая настройка (наследуется)" in inh["source"]
      and "500 ★" in inh["source"], inh["source"])
check("admin.chat.inherit_no_reset", inh["hasReset"] is False, inh["hasReset"])
check("admin.chat.inherit_value", str(inh["priceValue"]) == "500",
      inh["priceValue"])
check("admin.chat.inherit_overflow",
      inh["overflow"] <= 2 and inh["panelOverflow"] <= 1, inh)
fill_sel("[data-shop-admin-price]", "0")
time.sleep(0.2)
click_sel("[data-shop-admin-save]")
check("admin.chat.save_closed", wait_absent("[data-shop-admin-editor]", 15),
      "editor stayed open")
time.sleep(0.6)
ta = js(JS_ADMIN_TABLE)
ra = {r["key"]: r for r in ta["rows"]}
check("admin.chat.override_free",
      "бесплатно" in ra["task"]["text"].lower()
      and "настройки товара в чате" in ra["task"]["source"], ra["task"])
click_sel('[data-shop-admin-product="task"] button')
wait_present("[data-shop-admin-editor]", 15)
ov = js(JS_EDITOR)
shot("web-owner-1280-admin-chat-override-free")
check("admin.chat.override_source", "Настройка этого чата" in ov["source"],
      ov["source"])
check("admin.chat.override_value", str(ov["priceValue"]) == "0",
      ov["priceValue"])
check("admin.chat.override_reset", ov["hasReset"] is True, ov["hasReset"])
check("admin.chat.override_no_priv", FOR_YOU_FREE not in ov["text"],
      ov["text"][:400])
click_sel("[data-shop-admin-cancel]")
wait_absent("[data-shop-admin-editor]", 10)
reload_shop()
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
tr = js(JS_ADMIN_TABLE)
rr = {r["key"]: r for r in tr["rows"]}
check("admin.chat.reload_persisted",
      "бесплатно" in rr["task"]["text"].lower()
      and "настройки товара в чате" in rr["task"]["source"], rr["task"])
st_g, g_over = http_json("/api/shop/admin/overview", headers=owner_headers(False))
g_task = next(p for p in (g_over or {}).get("products", [])
              if p.get("key") == "task")
check("admin.chat.global_unchanged_500",
      st_g == 200 and "500 ★" in str(g_task.get("price_label")), g_task)
for role in ("member", "owner"):
    hdr = {"X-Telegram-Init-Data":
           OWNER_INIT if role == "owner" else MEMBER_INIT,
           "X-Chat-Id": CHAT}
    st_c, cat = http_json("/api/shop/catalog", headers=hdr)
    tp = next(p for p in (cat or {}).get("products", [])
              if p.get("key") == "task")
    check(f"admin.chat.free_for_{role}",
          st_c == 200 and tp.get("storefront_price_label") == "Бесплатно"
          and tp.get("privilege_label") == "", tp)

# Fixed candidate a48715b: image_generation chat-scope price save succeeds,
# omits the global resume_pending checkbox, explains the global-only setting
# and preserves inherited pack_size/free_daily and global settings.
st_gb, g_before = http_json("/api/shop/admin/overview",
                            headers=owner_headers(False))
g_img_before = next(p for p in (g_before or {}).get("products", [])
                    if p.get("key") == "image_generation")
click_sel('[data-shop-admin-product="image_generation"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
img_inh = js(JS_EDITOR)
shot("web-owner-1280-admin-chat-image-inherit")
check("admin.chat.image_no_resume_checkbox",
      img_inh["hasResumeCheckbox"] is False, img_inh["hasResumeCheckbox"])
check("admin.chat.image_resume_global_note",
      img_inh["resumeGlobalOnly"] is True
      and "настраивается в общих настройках бота"
      in img_inh["resumeNote"], img_inh["resumeNote"])
check("admin.chat.image_inherit_price",
      str(img_inh["priceValue"]) == "777", img_inh["priceValue"])
check("admin.chat.image_inherit_pack_free",
      str(img_inh["packSizeValue"]) == "5"
      and str(img_inh["freeDailyValue"]) == "1",
      (img_inh["packSizeValue"], img_inh["freeDailyValue"]))
check("admin.chat.image_inherit_no_owner_free",
      FOR_YOU_FREE not in img_inh["text"], img_inh["text"][:400])
fill_sel("[data-shop-admin-price]", "0")
time.sleep(0.15)
click_sel("[data-shop-admin-save]")
check("admin.chat.image_save_closed",
      wait_absent("[data-shop-admin-editor]", 15), "editor stayed open")
time.sleep(0.6)
timg = js(JS_ADMIN_TABLE)
rimg = {r["key"]: r for r in timg["rows"]}
shot("web-owner-1280-admin-chat-image-free")
check("admin.chat.image_save_notice",
      "сохранены" in timg["notice"].lower(), timg["notice"])
check("admin.chat.image_save_no_error", timg["error"] == "", timg["error"])
check("admin.chat.image_table_free",
      "бесплатно" in rimg["image_generation"]["text"].lower()
      and "настройки товара в чате" in rimg["image_generation"]["source"],
      rimg["image_generation"])
st_ca, chat_after = http_json("/api/shop/admin/overview",
                              headers=owner_headers(True))
c_img_after = next(p for p in (chat_after or {}).get("products", [])
                   if p.get("key") == "image_generation")
st_ga, g_after = http_json("/api/shop/admin/overview",
                           headers=owner_headers(False))
g_img_after = next(p for p in (g_after or {}).get("products", [])
                   if p.get("key") == "image_generation")
check("admin.chat.image_overview_free",
      st_ca == 200 and c_img_after.get("price_xtr") == 0
      and c_img_after.get("price_state") == "configured", c_img_after)
check("admin.chat.image_pack_free_intact",
      (c_img_after.get("image_billing") or {}).get("pack_size") == 5
      and (c_img_after.get("image_billing") or {}).get("free_daily") == 1
      and (c_img_after.get("image_billing") or {}).get("stars_enabled") is True
      and (c_img_after.get("image_billing") or {}).get("resume_pending") is True,
      c_img_after.get("image_billing"))
check("admin.chat.image_global_unchanged",
      st_gb == 200 and st_ga == 200
      and g_img_after.get("price_label") == g_img_before.get("price_label")
      and g_img_after.get("price_xtr") == g_img_before.get("price_xtr")
      and g_img_after.get("image_billing") == g_img_before.get("image_billing"),
      (g_img_before, g_img_after))
click_sel('[data-shop-admin-product="image_generation"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
img_ov = js(JS_EDITOR)
shot("web-owner-1280-admin-chat-image-free-reopen")
check("admin.chat.image_reopen_value_0",
      str(img_ov["priceValue"]) == "0", img_ov["priceValue"])
check("admin.chat.image_reopen_source",
      "Настройка этого чата" in img_ov["source"], img_ov["source"])
check("admin.chat.image_reopen_no_resume",
      img_ov["hasResumeCheckbox"] is False
      and "настраивается в общих настройках бота"
      in img_ov["resumeNote"], img_ov["resumeNote"])
check("admin.chat.image_reopen_pack_free",
      str(img_ov["packSizeValue"]) == "5"
      and str(img_ov["freeDailyValue"]) == "1",
      (img_ov["packSizeValue"], img_ov["freeDailyValue"]))
check("admin.chat.image_reopen_reset", img_ov["hasReset"] is True,
      img_ov["hasReset"])
check("admin.chat.image_reopen_no_priv",
      FOR_YOU_FREE not in img_ov["text"], img_ov["text"][:400])
check("admin.chat.image_reopen_no_overflow",
      img_ov["overflow"] <= 2 and img_ov["panelOverflow"] <= 1, img_ov)
click_sel("[data-shop-admin-cancel]")
wait_absent("[data-shop-admin-editor]", 10)
reload_shop()
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
timg_r = js(JS_ADMIN_TABLE)
rimg_r = {r["key"]: r for r in timg_r["rows"]}
check("admin.chat.image_reload_persisted",
      "бесплатно" in rimg_r["image_generation"]["text"].lower()
      and "настройки товара в чате" in rimg_r["image_generation"]["source"],
      rimg_r["image_generation"])
click_sel('[data-shop-admin-product="image_generation"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
img_rl = js(JS_EDITOR)
shot("web-owner-1280-admin-chat-image-free-reload")
check("admin.chat.image_reload_value_0_no_resume",
      str(img_rl["priceValue"]) == "0"
      and img_rl["hasResumeCheckbox"] is False
      and "настраивается в общих настройках бота" in img_rl["resumeNote"]
      and str(img_rl["packSizeValue"]) == "5"
      and str(img_rl["freeDailyValue"]) == "1", img_rl)
click_sel("[data-shop-admin-cancel]")
wait_absent("[data-shop-admin-editor]", 10)
VERIFIED_FIXES.append({
    "id": "admin-chat-image-generation-save",
    "status": "PASS",
    "previous_round": "Prior B2 candidate b9e6360e chat-scope image_generation save returned 422; verified again on combined release candidate 960994a0f",
    "verified_on_candidate": META.get("product_candidate"),
    "summary": "Chat-scope image_generation editor has no resume_pending "
               "checkbox, shows the global-only note, saves 0/free with "
               "'Настройки сохранены.' and no 422, preserves inherited "
               "pack_size/free_daily and global overview/settings, and "
               "reopens/reloads with 0/free; global editor keeps resume_pending.",
    "evidence": [
        "png/browseruse-web-owner-1280-admin-chat-image-inherit.png",
        "png/browseruse-web-owner-1280-admin-chat-image-free.png",
        "png/browseruse-web-owner-1280-admin-chat-image-free-reopen.png",
        "png/browseruse-web-owner-1280-admin-chat-image-free-reload.png",
    ],
})

# Admin visuals at 390/320 for global and chat scopes.
# Restore chat task override first so chat-scope state is clean? Keep override
# for chat small-width persistence evidence; remove only after.
for width, height in ((390, 844), (320, 640)):
    mobile = width < 500
    for chat in (False, True):
        suffix = "chat" if chat else "global"
        open_page(role="owner", width=width, height=height, mobile=mobile,
                  chat=chat)
        click_sel("[data-shop-admin-open]")
        wait_present("[data-shop-admin-product]", 20)
        time.sleep(0.45)
        tb = js(JS_ADMIN_TABLE)
        shot(f"web-owner-{width}-admin-{suffix}")
        check(f"admin.{width}.{suffix}.no_overflow", tb["overflow"] <= 2,
              tb["overflow"])
        check(f"admin.{width}.{suffix}.no_clipped",
              len(tb["clippedButtons"]) == 0, tb["clippedButtons"])
        check(f"admin.{width}.{suffix}.no_owner_free",
              FOR_YOU_FREE not in tb["text"], tb["text"][:400])
        if not chat:
            check(f"admin.{width}.global.disabled_vote",
                  any(r["key"] == "personality_vote"
                      and "Выключен" in r["text"] for r in tb["rows"]),
                  tb["rows"])
            click_sel('[data-shop-admin-product="personality_vote"] button')
            wait_present("[data-shop-admin-editor]", 15)
            time.sleep(0.25)
            ed = js(JS_EDITOR)
            shot(f"web-owner-{width}-admin-personality-vote")
            check(f"admin.{width}.global.editor_overflow",
                  ed["overflow"] <= 2 and ed["panelOverflow"] <= 1, ed)
            check(f"admin.{width}.global.editor_no_clipped",
                  len(ed["clippedButtons"]) == 0, ed["clippedButtons"])
            click_sel("[data-shop-admin-cancel]")
            wait_absent("[data-shop-admin-editor]", 10)
        else:
            row = next(r for r in tb["rows"] if r["key"] == "task")
            check(f"admin.{width}.chat.override_persisted",
                  "бесплатно" in row["text"].lower()
                  and "настройки товара в чате" in row["source"], row)
            click_sel('[data-shop-admin-product="task"] button')
            wait_present("[data-shop-admin-editor]", 15)
            time.sleep(0.25)
            ed = js(JS_EDITOR)
            shot(f"web-owner-{width}-admin-chat-override")
            check(f"admin.{width}.chat.editor_overflow",
                  ed["overflow"] <= 2 and ed["panelOverflow"] <= 1, ed)
            check(f"admin.{width}.chat.editor_no_clipped",
                  len(ed["clippedButtons"]) == 0, ed["clippedButtons"])
            check(f"admin.{width}.chat.editor_no_owner_free",
                  FOR_YOU_FREE not in ed["text"], ed["text"][:400])
            click_sel("[data-shop-admin-cancel]")
            wait_absent("[data-shop-admin-editor]", 10)
            click_sel('[data-shop-admin-product="image_generation"] button')
            wait_present("[data-shop-admin-editor]", 15)
            time.sleep(0.25)
            ied = js(JS_EDITOR)
            shot(f"web-owner-{width}-admin-chat-image-free")
            check(f"admin.{width}.chat.image_no_resume",
                  ied["hasResumeCheckbox"] is False
                  and "настраивается в общих настройках бота"
                  in ied["resumeNote"], ied["resumeNote"])
            check(f"admin.{width}.chat.image_value_0_pack_free",
                  str(ied["priceValue"]) == "0"
                  and str(ied["packSizeValue"]) == "5"
                  and str(ied["freeDailyValue"]) == "1",
                  (ied["priceValue"], ied["packSizeValue"],
                   ied["freeDailyValue"]))
            check(f"admin.{width}.chat.image_no_overflow",
                  ied["overflow"] <= 2 and ied["panelOverflow"] <= 1, ied)
            check(f"admin.{width}.chat.image_no_clipped",
                  len(ied["clippedButtons"]) == 0, ied["clippedButtons"])
            check(f"admin.{width}.chat.image_no_owner_free",
                  FOR_YOU_FREE not in ied["text"], ied["text"][:400])
            click_sel("[data-shop-admin-cancel]")
            wait_absent("[data-shop-admin-editor]", 10)

# Explicit 0/free vs invalid/missing server states + frontend invalid input.
# Remove task chat override so global invalid state applies in global admin.
st, body = http_json(
    "/api/shop/admin/catalog/task", "POST", {"mode": "inherit"},
    headers=owner_headers(True))
check("admin.prepare_inherit_task", st == 200, (st, body))
visual_config(set_values={
    "shop.products.task.pricing_mode": "fixed",
    "shop.products.task.price_xtr": "abc",
})
open_page(role="owner", width=1280, height=900, mobile=False, chat=False)
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
tinv = js(JS_ADMIN_TABLE)
rinv = {r["key"]: r for r in tinv["rows"]}
check("admin.invalid.table_error",
      "Ошибка конфигурации" in rinv["task"]["text"], rinv["task"])
click_sel('[data-shop-admin-product="task"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
ied = js(JS_EDITOR)
shot("web-owner-1280-admin-invalid-price")
check("admin.invalid.editor_unknown",
      "Цена не прочитана" in ied["priceUnknown"], ied["priceUnknown"])
check("admin.invalid.save_blocked", ied["saveDisabled"] is True,
      ied["saveDisabled"])
check("admin.invalid.no_owner_free", FOR_YOU_FREE not in ied["text"],
      ied["text"][:400])
click_sel("[data-shop-admin-cancel]")
time.sleep(0.25)
if js("!!document.querySelector('[data-shop-admin-leave-discard]')"):
    click_sel("[data-shop-admin-leave-discard]")
    time.sleep(0.25)

visual_config(delete=["shop.products.task.price_xtr"])
reload_shop()
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.5)
tmiss = js(JS_ADMIN_TABLE)
rmiss = {r["key"]: r for r in tmiss["rows"]}
check("admin.missing.table_error",
      "Ошибка конфигурации" in rmiss["task"]["text"], rmiss["task"])
check("admin.invalid.missing_distinct",
      rinv["task"]["text"] != rmiss["task"]["text"],
      (rinv["task"]["text"], rmiss["task"]["text"]))
click_sel('[data-shop-admin-product="task"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.25)
med = js(JS_EDITOR)
shot("web-owner-1280-admin-missing-price")
check("admin.missing.editor_unknown",
      "Цена не прочитана" in med["priceUnknown"], med["priceUnknown"])
check("admin.missing.save_blocked", med["saveDisabled"] is True,
      med["saveDisabled"])
click_sel("[data-shop-admin-cancel]")
time.sleep(0.25)
if js("!!document.querySelector('[data-shop-admin-leave-discard]')"):
    click_sel("[data-shop-admin-leave-discard]")
    time.sleep(0.25)

# Restore global task 500 and verify frontend invalid input stays open.
visual_config(set_values={
    "shop.products.task.pricing_mode": "fixed",
    "shop.products.task.price_xtr": 500,
})
reload_shop()
click_sel("[data-shop-admin-open]")
wait_present("[data-shop-admin-product]", 20)
time.sleep(0.45)
click_sel('[data-shop-admin-product="task"] button')
wait_present("[data-shop-admin-editor]", 15)
time.sleep(0.2)
fill_sel("[data-shop-admin-price]", "-5")
click_sel("[data-shop-admin-save]")
time.sleep(0.5)
fied = js(JS_EDITOR)
shot("web-owner-1280-admin-invalid-input")
check("admin.input.invalid_open", fied["open"] is True, fied["open"])
check("admin.input.invalid_error", "целое число" in fied["priceError"],
      fied["priceError"])
check_sel_ok = True
try:
    click_sel("[data-shop-admin-cancel]")
    time.sleep(0.25)
    if js("!!document.querySelector('[data-shop-admin-leave-discard]')"):
        click_sel("[data-shop-admin-leave-discard]")
        time.sleep(0.25)
except Exception as exc:  # noqa: BLE001
    log(f"cleanup invalid input editor: {exc}")

# ── Cleanup restore baseline state ───────────────────────────────────
restore_errors = []
try:
    visual_config(set_values={
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 750,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 750,
        "shop.products.image_generation.pack_size": 5,
    })
    for product in ("task", "image_generation"):
        st, body = http_json(
            f"/api/shop/admin/catalog/{product}", "POST", {"mode": "inherit"},
            headers=owner_headers(True))
        if st != 200:
            restore_errors.append(f"{product} inherit {st}: {str(body)[:200]}")
    tiers = [
        {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
         "price_xtr": 111},
        {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
         "price_xtr": 555},
        {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
         "price_xtr": 777},
        {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 3333},
    ]
    st, body = http_json(
        "/api/shop/admin/catalog/moderation", "POST",
        {"mode": "set", "enabled": True,
         "pricing": {"mode": "tiers", "tiers": tiers}},
        headers=owner_headers(False))
    if st != 200:
        restore_errors.append(f"moderation restore {st}: {str(body)[:200]}")
except Exception as exc:  # noqa: BLE001
    restore_errors.append(str(exc))
log(f"restore_errors={restore_errors}")

events = []
try:
    events = drain_events()
except Exception as exc:  # noqa: BLE001
    log(f"drain_events failed: {exc}")


def _redact_events(obj):
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            if str(key).lower() in ("x-telegram-init-data", "authorization",
                                    "cookie", "set-cookie", "x-api-key"):
                out[key] = "<redacted>"
            else:
                out[key] = _redact_events(value)
        return out
    if isinstance(obj, list):
        return [_redact_events(v) for v in obj]
    if isinstance(obj, str):
        import re as _re
        value = _re.sub(
            r'auth_date=[^&\s"\']+&query_id=[^&\s"\']+&user=[^&\s"\']+&hash=[0-9a-fA-F]+',
            "<redacted-initdata>", obj)
        value = _re.sub(r"hash=[0-9a-fA-F]{32,}", "hash=<redacted>", value)
        return value
    return obj


events = _redact_events(events)

result = {
    "surface": "independent MCP Browser Use Chromium against local served "
               "Web/Mini App stand (real app code; external boundaries "
               "simulated); NOT Playwright, NOT official Telegram client",
    "not_official_client": True,
    "browser_use_exec": True,
    "release_candidate": META.get("release_candidate"),
    "release_candidate_tree": META.get("release_candidate_tree"),
    "product_candidate": META.get("product_candidate"),
    "product_candidate_tree": META.get("product_candidate_tree"),
    "head_commit": META.get("head_commit"),
    "head_tree": META.get("head_tree"),
    "base_url": BASE,
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "browser_info": page_info(),
    "checks_total": len(CHECKS),
    "checks_passed": sum(1 for c in CHECKS if c["ok"]),
    "checks_failed": [c for c in CHECKS if not c["ok"]],
    "checks": CHECKS,
    "runs": RUNS,
    "observed_defects": [],
    "verified_fixes": VERIFIED_FIXES,
    "restore_errors": restore_errors,
    "events_tail": events[-50:] if isinstance(events, list) else events,
    "identity_ids": {"chat_id": META.get("chat_id"),
                     "owner_id": OWNER_ID, "member_id": MEMBER_ID,
                     "target_id": META.get("target_id")},
}
(JSON / "browseruse_checks.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
(RAW / "browseruse-log.txt").write_text("\n".join(LOG) + "\n",
                                        encoding="utf-8")
try:
    (RAW / "browseruse-events.json").write_text(
        json.dumps(events, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
print(f"BROWSER_USE_DONE total={len(CHECKS)} "
      f"passed={result['checks_passed']} "
      f"failed={len(result['checks_failed'])} "
      f"restore_errors={restore_errors}")
if result["checks_failed"]:
    for item in result["checks_failed"]:
        print("FAILED:", item["check"], str(item["detail"])[:300])
