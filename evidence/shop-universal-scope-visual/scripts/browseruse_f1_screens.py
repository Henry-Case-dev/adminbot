"""Supplemental independent Browser Use screenshots for F1 group notes/state.

Drives the real local stand in Browser Use's own Chromium (not Playwright) to
capture scrolled F1 screenshots: models_main (all-global-only) disabled with
explanation, memory_random (mixed) grantable with truthful note, and the same
after saving a chat group allow for models_main (UI remains truthful).
"""
from __future__ import annotations

import datetime
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

META = json.loads(Path(os.environ["BU_META"]).read_text(encoding="utf-8"))
OUT = Path(os.environ["BU_OUT"])
PNG = OUT / "png"
JSON = OUT / "json"
RAW = OUT / "raw"
for p in (PNG, JSON, RAW):
    p.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:" + str(META["port"])
CHAT = str(META["chat_id"])
OWNER = META["init_data_owner"]
CHAT_ID = str(Path(META.get("worktree", "")).name)
CHECKS = []
LOG = []
SHOTS = []


def log(msg):
    line = f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} {msg}"
    LOG.append(line)
    print(msg, flush=True)


def check(name, cond, detail=None):
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok, "detail": None if ok else detail})
    if not ok:
        log(f"FAIL {name}: {str(detail)[:300]}")
    return ok


def http_json(path, method="GET", body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw


def hdr():
    return {"X-Telegram-Init-Data": OWNER, "X-Chat-Id": CHAT}


def shot(name):
    path = PNG / f"browseruse-{name}.png"
    capture_screenshot(str(path))
    SHOTS.append(path.name)
    log(f"screenshot {path.name}")


def wait_present(sel, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if js("!!document.querySelector(" + json.dumps(sel) + ")"):
            return True
        time.sleep(0.15)
    return False


def click_sel(sel):
    js("(() => { const e=document.querySelector(" + json.dumps(sel)
       + "); if (e) e.scrollIntoView({block:'center',inline:'center'}); })()")
    time.sleep(0.15)
    box = js("(() => { const e=document.querySelector(" + json.dumps(sel)
             + "); if (!e) return null; const r=e.getBoundingClientRect();"
             " return {x:r.left+r.width/2,y:r.top+r.height/2,"
             " w:r.width,h:r.height}; })()")
    if not box or box.get("w", 0) <= 0:
        raise RuntimeError(f"click target missing: {sel}")
    click_at_xy(float(box["x"]), float(box["y"]))
    time.sleep(0.25)


def open_chat_scope(width, height, mobile):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
        deviceScaleFactor=1, mobile=mobile, screenWidth=width,
        screenHeight=height)
    time.sleep(0.15)
    goto_url(BASE + "/web/shop")
    wait_for_load()
    js("(() => { try { sessionStorage.setItem('adminbot.initData', "
       + json.dumps(OWNER) + "); localStorage.setItem("
       "'adminbot.active_chat_id', " + json.dumps(CHAT) + ");"
       " } catch (e) {} })()")
    goto_url(BASE + "/web/#/shop")
    wait_for_load()
    wait_present("[data-shop-products]", 25)
    time.sleep(0.6)
    click_sel("[data-shop-admin-open]")
    wait_present("[data-shop-admin-product]", 20)
    time.sleep(0.3)
    click_sel('[data-shop-admin-product="task"] button')
    wait_present("[data-shop-task-scope]", 20)
    js("(() => { const r=document.querySelector('[data-shop-task-scope]');"
       " if (r) r.scrollIntoView({block:'start'}); })()")
    time.sleep(0.2)
    click_sel('[data-shop-task-scope-tab="params"]')
    time.sleep(0.35)


def scroll_group(gid):
    js("(() => { const g=document.querySelector("
       "'[data-shop-task-scope-param-group=\"" + gid + "\"]');"
       " if (g) g.scrollIntoView({block:'center'}); })()")
    time.sleep(0.25)


def group_info(gid):
    return js("(() => { const g=document.querySelector("
              "'[data-shop-task-scope-param-group=\"" + gid + "\"]');"
              " if (!g) return null; const wr=g.querySelector("
              "'select[data-shop-task-scope-param-group-write]');"
              " const notes=[...g.querySelectorAll("
              "'[data-shop-task-scope-param-group-note]')]"
              ".map(x=>(x.innerText||'').replace(/\\s+/g,' ').trim());"
              " return {text:(g.innerText||'').replace(/\\s+/g,' ').trim(),"
              " disabled:wr?!!wr.disabled:null, value:wr?wr.value:null,"
              " title:wr?(wr.getAttribute('title')||''):null, notes:notes}; })()")


try:
    new_tab(BASE + "/web/")
    wait_for_load()
    log(f"F1_SCREENS_START candidate={META.get('product_candidate')} base={BASE}")
    open_chat_scope(1280, 900, False)
    mm = group_info("models_main")
    mr = group_info("memory_random")
    scroll_group("models_main")
    shot("f1-owner-1280-models-main-group")
    scroll_group("memory_random")
    shot("f1-owner-1280-memory-random-group")
    check("f1-bu-models-main-disabled-note",
          mm and mm["disabled"] is True and mm["value"] == ""
          and "В группе только общие настройки бота" in mm["text"]
          and "в отдельном чате они не меняются" in mm["text"]
          and mm["title"] in mm["notes"], mm)
    check("f1-bu-memory-random-mixed-note",
          mr and mr["disabled"] is False
          and "В чате меняются только параметры, доступные для отдельного чата"
          in mr["text"]
          and "общие настройки остаются заблокированными" in mr["text"]
          and mr["title"] in mr["notes"], mr)

    st, body = http_json(
        "/api/shop/admin/catalog/task", "POST",
        {"task_scope": {"version": 1,
                        "param_groups_write": {"models_main": "allow",
                                               "memory_random": "allow"}}},
        headers=hdr())
    check("f1-bu-api-saved-group-allow", st == 200,
          {"status": st, "body": str(body)[:250]})
    goto_url(BASE + "/web/shop")
    wait_for_load()
    goto_url(BASE + "/web/#/shop")
    wait_for_load()
    wait_present("[data-shop-products]", 25)
    time.sleep(0.6)
    click_sel("[data-shop-admin-open]")
    wait_present("[data-shop-admin-product]", 20)
    time.sleep(0.3)
    click_sel('[data-shop-admin-product="task"] button')
    wait_present("[data-shop-task-scope]", 20)
    click_sel('[data-shop-task-scope-tab="params"]')
    time.sleep(0.35)
    mm2 = group_info("models_main")
    mr2 = group_info("memory_random")
    scroll_group("models_main")
    shot("f1-owner-1280-models-main-allow-saved")
    scroll_group("memory_random")
    shot("f1-owner-1280-memory-random-allow-saved")
    check("f1-bu-saved-models-main-truthful",
          mm2 and mm2["disabled"] is True and mm2["value"] == ""
          and "В группе только общие настройки бота" in mm2["text"], mm2)
    check("f1-bu-saved-memory-random-allow",
          mr2 and mr2["disabled"] is False and mr2["value"] == "allow"
          and "общие настройки остаются заблокированными" in mr2["text"], mr2)
    api = http_json("/api/shop/admin/task-scope", headers=hdr())[1]
    params = {p["key"]: p for p in api["catalog"]["params"]}
    groups = {g["id"]: g for g in api["catalog"]["param_groups"]}
    check("f1-bu-saved-effective-truthful",
          params["models.llm_model_name"]["effective_write"] == "deny"
          and params["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
          and params["random.primary_provider"]["effective_write"] == "deny"
          and params["random.primary_provider"]["effective_write_reason"] == "not_per_chat"
          and params["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
          and groups["models_main"]["effective_write"] == "deny"
          and groups["memory_random"]["effective_write"] == "mixed",
          {"params": {k: params.get(k) for k in (
              "models.llm_model_name", "random.primary_provider",
              "memory.random_uses_conversation_variant")},
           "groups": {k: groups.get(k) for k in ("models_main", "memory_random")}})
    # Reset override for clean state.
    http_json("/api/shop/admin/catalog/task", "POST",
              {"task_scope_reset": True}, headers=hdr())

    # Mobile F1 scrolled screenshots
    open_chat_scope(390, 844, True)
    mm390 = group_info("models_main")
    mr390 = group_info("memory_random")
    scroll_group("models_main")
    shot("f1-owner-390-models-main-group")
    scroll_group("memory_random")
    shot("f1-owner-390-memory-random-group")
    check("f1-bu-390-group-notes",
          mm390 and mm390["disabled"] is True
          and "В группе только общие настройки бота" in mm390["text"]
          and mr390 and mr390["disabled"] is False
          and "общие настройки остаются заблокированными" in mr390["text"],
          {"models": mm390, "memory": mr390})
    open_chat_scope(320, 640, True)
    mm320 = group_info("models_main")
    mr320 = group_info("memory_random")
    scroll_group("models_main")
    shot("f1-owner-320-models-main-group")
    scroll_group("memory_random")
    shot("f1-owner-320-memory-random-group")
    check("f1-bu-320-group-notes",
          mm320 and mm320["disabled"] is True
          and "В группе только общие настройки бота" in mm320["text"]
          and mr320 and mr320["disabled"] is False
          and "общие настройки остаются заблокированными" in mr320["text"],
          {"models": mm320, "memory": mr320})
finally:
    pass

result = {
    "driver": "independent MCP Browser Use Chromium (browser_exec; own Chromium, not Playwright)",
    "candidate_product": META.get("product_candidate"),
    "candidate_tree": META.get("product_candidate_tree"),
    "checks_total": len(CHECKS),
    "checks_passed": sum(1 for c in CHECKS if c["ok"]),
    "checks_failed": [c for c in CHECKS if not c["ok"]],
    "checks": CHECKS,
    "screenshots": SHOTS,
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
(JSON / "browseruse_f1_screens.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
(RAW / "browseruse-f1-screens-log.txt").write_text(
    "\n".join(LOG) + "\n", encoding="utf-8")
print(f"F1_SCREENS_DONE total={len(CHECKS)} passed={result['checks_passed']} failed={len(result['checks_failed'])} shots={len(SHOTS)}")
