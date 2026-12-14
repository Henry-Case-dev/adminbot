"""VOTING-TIMERS-ADMIN-UI-01 — rendered Playwright matrix for the voting UI.

Real ``web/index.html`` + ``web/static/*`` served locally; ``/api/*`` is
stubbed.  This is a UI contract probe (not production acceptance): it drives
the actual rendered controls for the timers editor, active polls and decision
history at desktop and mobile viewports. The 320/390 inherited-status check
measures the rendered status pill against the viewport and its .shop-kv clip
box; document.scrollWidth alone cannot see that clip.

Run: .venv\\Scripts\\python.exe tools\\ui_voting_timers_admin_e2e.py
Evidence: plans/features/voting-timers-admin-ui-01/evidence/
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import ui_round1025_matrix as M  # noqa: E402  (server/TMA stub reuse)

PORT = M.PORT + 6
EVIDENCE = os.path.join(REPO, "plans", "features",
                        "voting-timers-admin-ui-01", "evidence")
os.makedirs(EVIDENCE, exist_ok=True)
RAW = os.path.join(EVIDENCE, "playwright-ui.json")
SHOTS = os.path.join(EVIDENCE, "shots")
os.makedirs(SHOTS, exist_ok=True)

VIEWPORTS = (
    ("desktop_1440x900", 1440, 900, False),
    ("desktop_1280x800", 1280, 800, False),
    ("narrow_desktop_1024x768", 1024, 768, False),
    ("mobile_390x844", 390, 844, True),
    ("mobile_320x700", 320, 700, True),
    ("mobile_landscape_844x390", 844, 390, True),
)

CHAT_ID = -1005778012842
OTHER_CHAT = -1001234567890


def _long(action: str, label: str, ranges, indefinite: int) -> dict:
    return {"action": action, "kind": "long", "label": label,
            "ranges": ranges, "indefinite": indefinite, "inherited": False}


def _one(action: str, kind: str, label: str, seconds: int) -> dict:
    return {"action": action, "kind": kind, "label": label,
            "vote_seconds": seconds, "inherited": False}


def _global_timers() -> dict:
    return {
        "ok": True, "available": True, "schema": "vote_timers/v1",
        "scope": "global", "chat_id": None, "can_edit": True,
        "inherited": False, "updated_at": "g1", "chat_title": "",
        "actions": [
            _long("mute", "Мут", [[3600, 600], [21600, 1200],
                                  [86400, 1800], [604800, 3600],
                                  [None, 10800]], 21600),
            _long("ban", "Бан", [[3600, 1800], [21600, 3600],
                                 [86400, 7200], [604800, 14400],
                                 [None, 28800]], 43200),
            _long("delete_new", "Удаление новых сообщений",
                  [[3600, 900], [21600, 1800], [86400, 3600],
                   [604800, 10800], [None, 21600]], 43200),
            _long("media_restrict", "Запрет медиа",
                  [[3600, 600], [21600, 1200], [86400, 1800],
                   [604800, 3600], [None, 7200]], 21600),
            _one("kick", "one_off", "Кик", 3600),
            _one("delete_message", "one_off", "Удаление сообщения", 300),
            _one("unmute", "reverse", "Снятие мута", 900),
            _one("unban", "reverse", "Разбан", 1800),
            _one("stop_delete", "reverse", "Прекращение автоудаления", 900),
            _one("media_unrestrict", "reverse", "Снятие запрета медиа", 600),
            _one("stop_periodic", "reverse", "Отмена периодического "
                                             "ограничения", 900),
        ],
        "preview": [], "raw": {"global": None, "chat": None},
        "note": "Таймеры разрешаются серверным механизмом.",
    }


def _chat_timers() -> dict:
    payload = _global_timers()
    payload.update({"scope": "chat", "chat_id": CHAT_ID, "updated_at": "c1",
                    "chat_title": "Тестовая", "inherited": False})
    for entry in payload["actions"]:
        entry["inherited"] = False
        if entry["action"] == "mute":
            entry["ranges"] = [[7200, 480], [None, 900]]
            entry["indefinite"] = 1200
        if entry["action"] == "kick":
            entry["vote_seconds"] = 123
    return payload


TIMERS = {None: _global_timers(), CHAT_ID: _chat_timers()}

ACTIVE = {
    "ok": True, "available": True, "scope": "chat", "chat_id": CHAT_ID,
    "items": [{
        "vote_id": "v-active-1", "kind": "moderation", "chat_id": CHAT_ID,
        "chat_title": "Тестовая", "scope_key": f"chat:{CHAT_ID}",
        "initiator_user_id": 111, "initiator_label": "@initiator",
        "action": "mute", "action_label": "Мут", "target_label": "@target",
        "duration_seconds": 86400, "duration_label": "1 д",
        "indefinite": False, "effect_duration_seconds": None,
        "conditions": [], "question": "Замутить @target на сутки?",
        "proposal_text": "Замутить @target на сутки", "created_at": None,
        "closes_at": None, "remaining_seconds": 540,
        "votes_for": 2, "votes_against": 1, "state": "open",
        "state_label": "Идёт голосование", "outcome": "open",
        "result_reason": "", "execution_ref": "", "failure_reason": "",
        "grant_id": "", "order_id": "o-1", "price_xtr": 25,
        "financial_state": "stars_paid", "refund_state": "none",
        "order_status": "delivered", "poll_message_id": 700,
        "pinned_message_id": 700,
        "poll_link": "https://t.me/c/5778012842/700",
    }],
    "note": "Счётчики отражают поданные голоса.",
}

HISTORY = [
    {
        "vote_id": "v-done-1", "kind": "moderation", "chat_id": CHAT_ID,
        "chat_title": "Тестовая", "initiator_user_id": 111,
        "initiator_label": "@initiator", "action": "ban",
        "action_label": "Бан", "target_label": "@target",
        "duration_seconds": None, "duration_label": "бессрочно",
        "indefinite": True, "conditions": [], "question": "Забанить?",
        "proposal_text": "Забанить @target навсегда", "created_at": None,
        "closes_at": None, "remaining_seconds": 0, "votes_for": 4,
        "votes_against": 2, "state": "executed", "outcome": "executed",
        "state_label": "Исполнено", "result_reason": "",
        "execution_ref": "grant-1", "failure_reason": "", "grant_id": "g-1",
        "order_id": "o-1", "price_xtr": 25, "financial_state": "stars_paid",
        "refund_state": "none", "order_status": "delivered",
        "poll_message_id": 701, "pinned_message_id": 701,
        "poll_link": "https://t.me/c/5778012842/701",
    },
    {
        "vote_id": "v-done-2", "kind": "moderation", "chat_id": CHAT_ID,
        "chat_title": "Тестовая", "initiator_user_id": 222,
        "initiator_label": "@other", "action": "mute",
        "action_label": "Мут", "target_label": "@target",
        "duration_seconds": 3600, "duration_label": "1 ч",
        "indefinite": False, "conditions": [], "question": "Замутить?",
        "proposal_text": "Замутить @target на час", "created_at": None,
        "closes_at": None, "remaining_seconds": 0, "votes_for": 1,
        "votes_against": 1, "state": "rejected", "outcome": "tie",
        "state_label": "Отклонено", "result_reason": "tie",
        "execution_ref": "", "failure_reason": "", "grant_id": "",
        "order_id": "o-2", "price_xtr": 25, "financial_state": "stars_paid",
        "refund_state": "confirmed", "order_status": "refunded",
        "poll_message_id": 702, "pinned_message_id": 702,
        "poll_link": "https://t.me/c/5778012842/702",
    },
    {
        "vote_id": "v-done-3", "kind": "moderation", "chat_id": OTHER_CHAT,
        "chat_title": "Второй чат", "initiator_user_id": 333,
        "initiator_label": "@third", "action": "kick",
        "action_label": "Кик", "target_label": "@gone",
        "duration_seconds": None, "duration_label": "—",
        "indefinite": False, "conditions": [], "question": "Кикнуть?",
        "proposal_text": "Кикнуть @gone", "created_at": None,
        "closes_at": None, "remaining_seconds": 0, "votes_for": 0,
        "votes_against": 0, "state": "rejected", "outcome": "no_votes",
        "state_label": "Отклонено", "result_reason": "no_votes",
        "execution_ref": "", "failure_reason": "", "grant_id": "",
        "order_id": "o-3", "price_xtr": None, "financial_state": "zero_price",
        "refund_state": "none", "order_status": "delivered",
        "poll_message_id": 703, "pinned_message_id": 703,
        "poll_link": "https://t.me/c/1234567890/703",
    },
]

OVERVIEW = {
    "ok": True, "currency": "XTR", "chat_id": CHAT_ID,
    "catalog_version": "v", "updated_at": None,
    "scope": {"kind": "chat", "chat_id": CHAT_ID, "label": "Чат",
              "can_edit": True, "can_access_chat": True, "source": "chat"},
    "checkout": {"state": "open"},
    "products": [],
    "orders": [], "replacements": [], "orders_available": True,
    "orders_note": "", "actions": [], "actions_available": True,
    "actions_note": "",
    "finance": {"available": True, "gross_xtr": 0, "refunds_xtr": 0,
                 "net_xtr": 0, "pending_refunds": 0, "pending_refunds_xtr": 0,
                 "confirmed_refunds": 0, "paid_orders": 0, "free_orders": 0,
                 "admin_runs": 0, "operations": [], "note": ""},
    "kpi": {"revenue_xtr": 0, "purchases": 0, "free_orders": 0,
            "admin_runs": 0, "active_actions": 0, "refunds_xtr": 0, "note": ""},
    "emergency": {"scope_key": f"chat:{CHAT_ID}", "scope_label": "Чат",
                   "global": {}, "chat": {}},
    "settings": {
        "checkout": {"state": "open"},
        "payment_secret_configured": True,
        "context_provider_configured": True,
        "scope_mode": "chat", "scope_label": "Чат",
        "native_panel": {"available": False},
        "voting": None, "image": None,
        "inheritance": {"catalog_scope": "chat", "local_override": False,
                        "source_label": "Настройки чата",
                        "catalog_note": "", "chat_note": ""},
        "executors": [],
    },
    "note": "",
}


def _chat_timers_for(chat_id: int, title: str) -> dict:
    payload = json.loads(json.dumps(_global_timers()))
    payload.update({"scope": "chat", "chat_id": chat_id, "updated_at": "c1",
                    "chat_title": title, "inherited": False})
    for entry in payload["actions"]:
        entry["inherited"] = False
        if entry["action"] == "mute":
            entry["ranges"] = [[7200, 480], [None, 900]]
            entry["indefinite"] = 1200
        if entry["action"] == "kick":
            entry["vote_seconds"] = 123
    return payload


def _timers_body(chat_id) -> dict:
    if chat_id is None:
        return TIMERS[None]
    payload = TIMERS.get(chat_id)
    if payload is None:
        payload = _chat_timers_for(chat_id, "Второй чат")
        TIMERS[chat_id] = payload
    return payload


def _history_page(query: dict) -> dict:
    items = list(HISTORY)
    chat_id = query.get("chat_id")
    if chat_id:
        items = [x for x in items if str(x["chat_id"]) == str(chat_id)]
    state = query.get("state")
    if state:
        items = [x for x in items if x["state"] == state]
    action = query.get("action")
    if action:
        items = [x for x in items if x["action"] == action]
    member = query.get("member")
    if member:
        items = [x for x in items
                 if str(x["initiator_user_id"]) == str(member)]
    q = (query.get("q") or "").casefold()
    if q:
        items = [x for x in items
                 if q in (x["proposal_text"] or "").casefold()]
    total = len(items)
    try:
        limit = max(1, min(int(query.get("limit") or 25), 200))
        offset = max(0, int(query.get("offset") or 0))
    except ValueError:
        limit, offset = 25, 0
    page = items[offset:offset + limit]
    return {"ok": True, "available": True, "items": page, "total": total,
            "limit": limit, "offset": offset,
            "has_more": offset + len(page) < total, "note": ""}


class _Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):  # noqa: N802
        p = path.split("?")[0]
        if p.startswith("/static/"):
            rel = "web/static/" + p[len("/static/"):]
        elif p.startswith("/web/"):
            rel = p[1:]
        elif p in ("/", "", "/index.html"):
            rel = "web/index.html"
        else:
            rel = p.lstrip("/")
        return os.path.join(REPO, rel.replace("/", os.sep))

    def log_message(self, *args):
        pass


def _start_server() -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _parse_query(url: str) -> dict:
    from urllib.parse import parse_qs, urlsplit
    return {k: v[-1] for k, v in parse_qs(urlsplit(url).query).items()}


def _api_response(route) -> tuple[int, dict]:
    url = route.request.url
    path = url.split("?")[0]
    method = route.request.method.upper()
    headers = {k.lower(): v for k, v in (route.request.headers or {}).items()}
    raw_chat = headers.get("x-chat-id")
    chat_id = int(raw_chat) if raw_chat not in (None, "") else None
    if path.endswith("/api/access/chats"):
        return 200, [
            {"chat_id": CHAT_ID, "title": "Тестовая", "is_dm": False,
             "photo_file_id": None, "access": "admin"},
            {"chat_id": OTHER_CHAT, "title": "Второй чат", "is_dm": False,
             "photo_file_id": None, "access": "admin"},
            {"chat_id": 5885953495, "title": "Личные сообщения", "is_dm": True,
             "photo_file_id": None, "access": "dm"},
        ]
    if path.endswith("/api/shop/admin/overview"):
        payload = dict(OVERVIEW)
        payload["chat_id"] = chat_id
        payload["scope"] = dict(OVERVIEW["scope"], chat_id=chat_id,
                                kind="chat" if chat_id else "global",
                                label="Чат" if chat_id else "Весь бот")
        payload["settings"] = dict(OVERVIEW["settings"],
                                   scope_mode="chat" if chat_id else "global",
                                   scope_label="Чат" if chat_id else "Весь бот")
        return 200, payload
    if path.endswith("/api/shop/admin/vote-timers") and method == "GET":
        return 200, _timers_body(chat_id)
    if path.endswith("/api/shop/admin/vote-timers/preview") and method == "POST":
        body = json.loads(route.request.post_data or "{}")
        effect = body.get("effect_seconds")
        ranges = body.get("ranges") or []
        matched = None
        for index, row in enumerate(ranges):
            bound = row[0]
            if bound is None or (effect is not None and effect <= bound):
                matched = {"index": index, "max_effect_seconds": bound}
                break
        vote = ranges[matched["index"]][1] if matched else 900
        return 200, {
            "ok": True, "action": body.get("action"), "kind": "long",
            "label": "Мут", "vote_seconds": vote,
            "vote_label": "15 мин", "effect_seconds": effect,
            "effect_label": "2 ч" if effect == 7200 else "1 ч",
            "indefinite": bool(body.get("indefinite")),
            "matched_range": matched or {"index": None,
                                          "max_effect_seconds": None},
            "source": "chat" if chat_id is not None else "global",
            "inherited": False, "used_draft": True,
        }
    if path.endswith("/api/shop/admin/vote-timers") and method == "POST":
        body = json.loads(route.request.post_data or "{}")
        payload = json.loads(json.dumps(_timers_body(chat_id)))
        if body.get("mode") == "inherit":
            payload["inherited"] = True
            payload["updated_at"] = "c-inherit"
            payload["note"] = "Чат снова наследует глобальные таймеры."
            TIMERS[chat_id] = payload
            return 200, payload
        timers = body.get("timers") or {}
        applied = {"quorum": "quorum" in timers}
        by_action = {a["action"]: a for a in payload["actions"]}
        for action, value in timers.items():
            if action == "one_off":
                for name, seconds in value.items():
                    if name in by_action:
                        by_action[name]["vote_seconds"] = seconds
                continue
            if action in by_action:
                by_action[action]["ranges"] = value.get("ranges")
                by_action[action]["indefinite"] = value.get("indefinite")
        payload["updated_at"] = "c-saved"
        payload["note"] = "Таймеры сохранены."
        payload["_applied"] = applied
        TIMERS[chat_id] = payload
        return 200, payload
    if path.endswith("/api/shop/admin/votes"):
        payload = dict(ACTIVE)
        payload["chat_id"] = chat_id
        return 200, payload
    if path.endswith("/api/shop/admin/votes/history"):
        return 200, _history_page(_parse_query(url))
    if path.endswith("/api/shop/catalog"):
        return 200, {"currency": "XTR", "products": [], "checkout": {
            "state": "open", "paid": False, "free": True,
            "admin_bypass": True}}
    if path.endswith("/api/shop/orders"):
        return 200, {"orders": [], "count": 0}
    if path.endswith("/api/shop/balance"):
        return 200, {"free": {"available": False}}
    if path.endswith("/api/config"):
        return 200, (M.CONFIG_STUB_CHAT if chat_id is not None
                     else M.CONFIG_STUB)
    if path.endswith("/api/config/keys/status"):
        return 200, {"keys": []}
    for marker, payload in M.API_STUBS:
        if path.endswith(marker):
            return 200, payload
    return 200, {}


PROBE_JS = r"""
(() => {
  const de = document.documentElement;
  // The layout contract must be measured in its natural state. Earlier
  // clicks can make a browser scroll an overflow:hidden .shop-kv sideways,
  // which would hide the very clipping checked below.
  document.querySelectorAll('.shop-kv').forEach(kv => { kv.scrollLeft = 0; });
  const rows = [...document.querySelectorAll('[data-shop-timer-row]')];
  const one = document.querySelector('[data-shop-timer-oneoff]');
  const save = document.querySelector('[data-shop-timers-save]');
  const add = document.querySelector('[data-shop-timer-add]');
  const preview = document.querySelector('[data-shop-preview-run]');
  const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
    return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width),
            h: Math.round(b.height)}; };
  return {
    vw: window.innerWidth, vh: window.innerHeight,
    scrollWidth: de.scrollWidth,
    horizontalOverflow: de.scrollWidth > window.innerWidth + 1,
    timersScope: (document.querySelector('[data-shop-timers-scope]')||{}).textContent?.trim() || '',
    timersSource: (document.querySelector('[data-shop-timers-source]')||{}).textContent?.trim() || '',
    timerRows: rows.length,
    rowColumns: rows.length ? getComputedStyle(rows[0]).gridTemplateColumns : '',
    addRect: r(add), saveRect: r(save), previewRect: r(preview),
    oneOff: !!one,
    oneOffRect: r(one),
    rowActionRect: r(document.querySelector('[data-shop-timer-row] .shop-timer-row-actions button')),
    rowActionHeight: (() => { const b = document.querySelector('[data-shop-timer-row] .shop-timer-row-actions button'); return b ? getComputedStyle(b).minHeight + '|' + Math.round(b.getBoundingClientRect().height) : ''; })(),
    quorumText: /кворум|минимальн\w* голос|порог одобрения/i.test(document.body.innerText),
    rules: !!document.querySelector('[data-shop-timer-rules]'),
    previewResult: !!document.querySelector('[data-shop-preview-result]'),
    errorText: (document.querySelector('[data-shop-timers-error]')||{}).textContent?.trim() || '',
    noticeText: (document.querySelector('[data-shop-timers-notice]')||{}).textContent?.trim() || '',
    dirty: !!document.querySelector('[data-shop-timers-dirty]'),
    votes: document.querySelectorAll('[data-shop-vote]').length,
    history: document.querySelectorAll('[data-shop-history]').length,
    historyDetails: document.querySelectorAll('[data-shop-history-details]').length,
    // 320 regression: document.scrollWidth alone stays 320 because .shop-kv
    // clips its overflow. Every visible admin node must also stay in the
    // viewport, and the timers inheritance value must fit the .shop-kv box.
    clippedNodes: [...document.querySelectorAll('[data-shop-admin] *')]
      .filter(n => {
        const cs = getComputedStyle(n);
        if (cs.display === 'none' || cs.visibility === 'hidden') return false;
        if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') return false;
        const b = n.getBoundingClientRect();
        return b.width > 0 && (b.right > window.innerWidth + 1 || b.left < -1);
      })
      .map(n => ({tag: n.tagName, cls: String(n.className).slice(0, 60),
                  text: (n.innerText || '').slice(0, 80)})),
    timersStatus: (() => {
      const s = [...document.querySelectorAll('.shop-kv__row strong')]
        .find(n => (n.textContent || '').includes('Наследуют глобальную таблицу'));
      if (!s) return null;
      const kv = s.closest('.shop-kv');
      const b = s.getBoundingClientRect();
      const k = kv ? kv.getBoundingClientRect() : null;
      return {right: Math.round(b.right * 100) / 100,
              kvRight: k ? Math.round(k.right * 100) / 100 : null,
              insideViewport: b.right <= window.innerWidth + 0.5,
              insideKv: !!k && b.right <= k.right + 0.5};
    })(),
  };
})()
"""


def _route_api(route) -> None:
    try:
        status, payload = _api_response(route)
    except Exception as exc:  # noqa: BLE001
        status, payload = 500, {"error": str(exc)}
    route.fulfill(status=status, content_type="application/json",
                  body=json.dumps(payload, ensure_ascii=False))


def _check_inherited_status(browser) -> dict:
    """Rendered 320/390 check of the longest admin status value.

    The chat inherits the global timers table here, so the status pill reads
    «Наследуют глобальную таблицу». Document-level scrollWidth stays clean
    because .shop-kv clips, so the check measures the rendered node and the
    .shop-kv box itself.
    """
    result = {"checks": {}, "failures": []}
    for width, height in ((320, 700), (390, 844)):
        payload = json.loads(json.dumps(_global_timers()))
        payload.update({"scope": "chat", "chat_id": CHAT_ID, "updated_at": "c1",
                        "chat_title": "Тестовая", "inherited": True})
        TIMERS[CHAT_ID] = payload
        ctx = browser.new_context(viewport={"width": width, "height": height},
                                  is_mobile=True, has_touch=True)
        try:
            ctx.add_init_script(M.TMA_STUB)
            ctx.add_init_script(
                "() => localStorage.setItem('adminbot.active_chat_id', '%s')"
                % CHAT_ID)
            ctx.route("**/api/**", _route_api)
            page = ctx.new_page()
            page.goto("http://127.0.0.1:%d/web/index.html#/shop" % PORT,
                      wait_until="load")
            page.wait_for_selector("[data-shop-page]", timeout=20000)
            _open_admin(page)
            page.click("[data-shop-admin-tab='settings']")
            page.wait_for_selector("[data-shop-timers]", timeout=15000)
            page.wait_for_function(
                "() => [...document.querySelectorAll('.shop-kv__row strong')]"
                ".some(n => (n.textContent || '').includes("
                "'Наследуют глобальную таблицу'))", timeout=15000)
            page.wait_for_timeout(300)
            facts = page.evaluate(PROBE_JS)
            result["checks"][str(width)] = facts
            if facts["horizontalOverflow"]:
                result["failures"].append(
                    "%dpx: document overflows horizontally" % width)
            if facts["clippedNodes"]:
                result["failures"].append(
                    "%dpx: visible admin nodes leave the viewport: %s"
                    % (width, json.dumps(facts["clippedNodes"],
                                         ensure_ascii=False)))
            status = facts.get("timersStatus")
            if status is None:
                result["failures"].append(
                    "%dpx: timers inheritance status row is missing" % width)
            elif not (status["insideViewport"] and status["insideKv"]):
                result["failures"].append(
                    "%dpx: timers inheritance status is clipped: %s"
                    % (width, json.dumps(status, ensure_ascii=False)))
            page.screenshot(path=os.path.join(
                SHOTS, "inherited-%d-settings.png" % width), full_page=False)
            try:
                page.locator("[data-shop-timers]").screenshot(
                    path=os.path.join(SHOTS, "inherited-%d-timers.png" % width))
            except Exception as exc:  # noqa: BLE001
                result["failures"].append(
                    "%dpx: timers screenshot: %s" % (width, str(exc)[:160]))
        except Exception as exc:  # noqa: BLE001
            result["failures"].append("%dpx: probe: %s" % (width, str(exc)[:300]))
        finally:
            ctx.close()
    TIMERS[CHAT_ID] = _chat_timers()
    return result


def _click_text(page, selector: str, text: str) -> bool:
    for el in page.query_selector_all(selector):
        try:
            if text in (el.inner_text() or ""):
                el.click()
                return True
        except Exception:
            continue
    return False


def _open_admin(page) -> None:
    page.wait_for_selector("[data-shop-admin-open]", timeout=15000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-tab='settings']", timeout=15000)


def _open_settings(page) -> None:
    page.click("[data-shop-admin-tab='settings']")
    page.wait_for_selector("[data-shop-timers]", timeout=15000)
    page.wait_for_selector("[data-shop-timer-row]", timeout=15000)


def _run_viewport(browser, key: str, width: int, height: int, mobile: bool):
    TIMERS[None] = _global_timers()
    TIMERS[CHAT_ID] = _chat_timers()
    TIMERS[OTHER_CHAT] = _chat_timers_for(OTHER_CHAT, "Второй чат")
    result = {"viewport": {"width": width, "height": height},
              "checks": {}, "failures": [], "console": []}
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=mobile, has_touch=mobile)
    ctx.add_init_script(M.TMA_STUB)
    ctx.add_init_script(
        "() => localStorage.setItem('adminbot.active_chat_id', '%s')" % CHAT_ID)

    ctx.route("**/api/**", _route_api)
    page = ctx.new_page()
    page.on("console", lambda m: result["console"].append(
        "%s: %s" % (m.type, m.text[:200])) if m.type == "error" else None)
    page.on("pageerror", lambda e: result["failures"].append(
        "pageerror: " + str(e)[:300]))
    url = "http://127.0.0.1:%d/web/index.html#/shop" % PORT
    try:
        page.goto(url, wait_until="load")
        page.wait_for_selector("[data-shop-page]", timeout=20000)
        _open_admin(page)
        page.wait_for_selector("[data-shop-admin-tab='votes']", timeout=10000)
        _open_settings(page)
        page.wait_for_timeout(300)
        result["checks"]["initial"] = page.evaluate(PROBE_JS)

        # Edit a voting timer, add a range, preview, then save.
        rows = page.query_selector_all("[data-shop-timer-row]")
        if len(rows) < 2:
            result["failures"].append("mute must render its ranges")
        else:
            vote = rows[0].query_selector_all("input[type=number]")
            vote[1].fill("11")
            page.click("[data-shop-timer-add]")
            page.wait_for_timeout(250)
            added = page.evaluate(PROBE_JS)
            result["checks"]["after_add"] = added
            if added["timerRows"] <= len(rows):
                result["failures"].append("add range did not add a row")
            if not added["dirty"]:
                result["failures"].append("add range did not mark dirty")

            # Local validation keeps the input and shows an error by the row.
            rows = page.query_selector_all("[data-shop-timer-row]")
            inputs = rows[0].query_selector_all("input[type=number]")
            inputs[0].fill("3")
            page.wait_for_timeout(100)
            page.click("[data-shop-timers-save]")
            page.wait_for_timeout(300)
            invalid = page.evaluate(PROBE_JS)
            result["checks"]["invalid"] = invalid
            if "больше предыдущего" not in invalid["errorText"] and \
                    not page.query_selector(".shop-field__error"):
                result["failures"].append(
                    "overlapping range error is not visible next to the row")
            if page.query_selector("[data-shop-timers-notice]"):
                result["failures"].append(
                    "success notice shown before server confirmation")
            inputs[0].fill("1")
            # Duplicate of the second bound (1 h) yields the same error; set
            # a valid 30 min upper bound for the first row.
            inputs[0].fill("0.5")
            page.wait_for_timeout(150)

            page.click("[data-shop-preview-run]")
            page.wait_for_selector("[data-shop-preview-result]", timeout=10000)
            preview = page.evaluate(PROBE_JS)
            result["checks"]["preview"] = preview
            if not preview["previewResult"]:
                result["failures"].append("preview result did not render")

            page.click("[data-shop-timers-save]")
            page.wait_for_function(
                "() => !!document.querySelector('[data-shop-timers-notice]')",
                timeout=10000)
            saved = page.evaluate(PROBE_JS)
            result["checks"]["saved"] = saved
            if "сохранены" not in saved["noticeText"].lower():
                result["failures"].append("save notice missing")
            if saved["dirty"]:
                result["failures"].append("saved draft still dirty")

            # Reopen: reload the page and check the saved value came back.
            page.reload(wait_until="load")
            page.wait_for_selector("[data-shop-page]", timeout=20000)
            _open_admin(page)
            _open_settings(page)
            page.wait_for_timeout(300)
            reloaded = page.evaluate(PROBE_JS)
            result["checks"]["reloaded"] = reloaded
            first_vote = page.query_selector_all(
                "[data-shop-timer-row='0'] input[type=number]")
            if len(first_vote) < 2:
                result["failures"].append("saved timer row missing after reload")

            # Scope switch: dirty a value, try another chat, stay, then
            # discard through the leave prompt and verify the scope changed.
            page.query_selector_all(
                "[data-shop-timer-row='0'] input[type=number]")[1].fill("13")
            page.wait_for_timeout(100)
            page.click(".scope-trigger")
            page.wait_for_selector("#scope-panel", timeout=5000)
            _click_text(page, "#scope-panel .scope-option", "Второй чат")
            page.wait_for_timeout(300)
            prompt = page.query_selector("[data-shop-admin-leave]")
            result["checks"]["leave_prompt"] = bool(prompt)
            if prompt is None:
                result["failures"].append(
                    "switching scope with a dirty timer draft shows no guard")
            else:
                if page.query_selector("[data-shop-admin-leave-stay]"):
                    page.click("[data-shop-admin-leave-stay]")
                page.wait_for_timeout(200)
                stayed = page.evaluate(PROBE_JS)
                result["checks"]["stayed"] = stayed
                if "Первый" in stayed["timersScope"]:
                    result["failures"].append("stay still changed scope")
                page.click(".scope-trigger")
                page.wait_for_selector("#scope-panel", timeout=5000)
                _click_text(page, "#scope-panel .scope-option", "Второй чат")
                page.wait_for_timeout(200)
                if page.query_selector("[data-shop-admin-leave-discard]"):
                    page.click("[data-shop-admin-leave-discard]")
                page.wait_for_timeout(600)
                switched = page.evaluate(PROBE_JS)
                result["checks"]["switched"] = switched
                if "Второй чат" not in switched["timersScope"]:
                    result["failures"].append(
                        "scope did not switch after discarding the draft")

            # Active votes and history are real rendered surfaces.
            page.click("[data-shop-admin-tab='votes']")
            page.wait_for_selector("[data-shop-vote]", timeout=10000)
            votes = page.evaluate(PROBE_JS)
            result["checks"]["votes"] = votes
            if votes["votes"] != 1:
                result["failures"].append("active votes did not render")
            if votes["quorumText"]:
                result["failures"].append("quorum wording is visible")

            page.click("[data-shop-admin-tab='history']")
            page.wait_for_selector("[data-shop-history]", timeout=10000)
            hist = page.evaluate(PROBE_JS)
            result["checks"]["history"] = hist
            if hist["history"] < 2:
                result["failures"].append("history rows did not render")
            page.click("[data-shop-history] .shop-history__head")
            page.wait_for_selector("[data-shop-history-details]", timeout=5000)
            hist_open = page.evaluate(PROBE_JS)
            result["checks"]["history_open"] = hist_open
            if hist_open["historyDetails"] < 1:
                result["failures"].append("history details did not expand")
            page.fill("[data-shop-history-q]", "навсегда")
            page.press("[data-shop-history-q]", "Enter")
            page.wait_for_timeout(500)
            filtered = page.evaluate(PROBE_JS)
            result["checks"]["history_filtered"] = filtered
            if filtered["history"] != 1:
                result["failures"].append(
                    "history search did not filter through the server")
            page.fill("[data-shop-history-q]", "")
            page.press("[data-shop-history-q]", "Enter")
            page.wait_for_timeout(400)

            # Return to the timer surface for the geometry and mobile-card
            # checks (the vote/history tabs unmount it).
            page.click("[data-shop-admin-tab='settings']")
            page.wait_for_selector("[data-shop-timer-row]", timeout=10000)
            page.wait_for_timeout(300)
            final = page.evaluate(PROBE_JS)
            result["checks"]["final_timers"] = final
            if final["horizontalOverflow"]:
                result["failures"].append(
                    "settings horizontal overflow: %s > %s"
                    % (final["scrollWidth"], final["vw"]))
            for name in ("saveRect", "addRect", "previewRect"):
                rect = final.get(name)
                if not rect:
                    result["failures"].append(name + " missing")
                    continue
                if rect["x"] < 0 or rect["x"] + rect["w"] > final["vw"] + 1:
                    result["failures"].append(name + " clipped horizontally")
            if mobile and width <= 767:
                if final["rowColumns"] and len(
                        final["rowColumns"].split()) > 1:
                    result["failures"].append(
                        "mobile timer rows are not stacked cards")
            page.screenshot(
                path=os.path.join(SHOTS, key + "-timers.png"),
                full_page=True)
            try:
                page.locator("[data-shop-timers]").screenshot(
                    path=os.path.join(SHOTS, key + "-timers-panel.png"))
            except Exception as exc:  # noqa: BLE001
                result["failures"].append(
                    "timers panel screenshot: " + str(exc)[:200])
            # Restore inheritance: armed inline confirmation then server
            # delete; the source label must switch to inherited.
            if page.query_selector("[data-shop-timers-restore]"):
                page.click("[data-shop-timers-restore]")
                page.wait_for_selector(
                    "[data-shop-timers-restore-confirm]", timeout=5000)
                page.click("[data-shop-timers-restore-confirm]")
                page.wait_for_function(
                    "() => /наследует/.test((document.querySelector("
                    "'[data-shop-timers-source]')||{}).textContent || '')",
                    timeout=10000)
                restored = page.evaluate(PROBE_JS)
                result["checks"]["restored"] = restored
                if not page.query_selector(
                        "[data-shop-timers-restore]"):
                    pass
                else:
                    result["failures"].append(
                        "restore inheritance did not remove the override")
            else:
                result["failures"].append(
                    "restore-inheritance control is missing for a chat override")
            for anchor, suffix in (
                    ("[data-shop-timer-editor]", "editor"),
                    ("[data-shop-timer-oneoff='kick']", "oneoff"),
                    ("[data-shop-timers-save]", "savebar"),
                    ("[data-shop-preview-run]", "preview")):
                try:
                    page.locator(anchor).first.scroll_into_view_if_needed()
                    page.wait_for_timeout(120)
                    page.screenshot(path=os.path.join(
                        SHOTS, "%s-%s-view.png" % (key, suffix)))
                except Exception as exc:  # noqa: BLE001
                    result["failures"].append(
                        "%s view screenshot: %s" % (suffix, str(exc)[:160]))
            page.click("[data-shop-admin-tab='votes']")
            page.wait_for_selector("[data-shop-vote]", timeout=10000)
            votes_probe = page.evaluate(PROBE_JS)
            result["checks"]["final_votes"] = votes_probe
            if votes_probe["horizontalOverflow"]:
                result["failures"].append("votes horizontal overflow")
            page.screenshot(
                path=os.path.join(SHOTS, key + "-votes.png"), full_page=True)
            page.click("[data-shop-admin-tab='history']")
            page.wait_for_selector("[data-shop-history]", timeout=10000)
            hist_probe = page.evaluate(PROBE_JS)
            result["checks"]["final_history"] = hist_probe
            if hist_probe["horizontalOverflow"]:
                result["failures"].append("history horizontal overflow")
            page.screenshot(
                path=os.path.join(SHOTS, key + "-history.png"), full_page=True)
    except Exception as exc:  # noqa: BLE001
        result["failures"].append("probe: " + str(exc)[:400])
    finally:
        ctx.close()
    return result


def main() -> int:
    from playwright.sync_api import sync_playwright

    httpd = _start_server()
    out = {"candidate": "VOTING-TIMERS-ADMIN-UI-01", "viewports": {}}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for key, width, height, mobile in VIEWPORTS:
                    out["viewports"][key] = _run_viewport(
                        browser, key, width, height, mobile)
                out["inherited_status"] = _check_inherited_status(browser)
            finally:
                browser.close()
    finally:
        httpd.shutdown()
    failures = []
    for key, value in out["viewports"].items():
        failures.extend("%s: %s" % (key, item) for item in value["failures"])
    for item in out.get("inherited_status", {}).get("failures", []):
        failures.append("inherited_status: " + item)
    out["failures"] = failures
    with open(RAW, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print("UI-E2E %s | failures=%d | %s"
          % ("FAIL" if failures else "PASS", len(failures), RAW))
    for item in failures:
        print(" -", item)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
