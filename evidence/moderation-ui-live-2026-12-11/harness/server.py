#!/usr/bin/env python3
"""Static UI harness for MODERATION-PREVIEW-SELECTOR-01 rendered verification.

Serves the REAL web/index.html, web/app.js, web/static/** from the repo and
mocks ONLY /api/** with controlled fixtures. The only harness injection is a
fake Telegram initData so the real app boots outside Telegram.

Control:
  GET /__scenario?name=normal|stale|network|timeout|preview422|empty|save_422|save_ok
  GET /__log        -> JSON request log
  GET /__reset      -> reset log + scenario
"""
import json
import os
import socket
import threading
import time
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

REPO = "/workspace/adminbot"
WEB = os.path.join(REPO, "web")
PORT = 8899
LOCK = threading.Lock()

STATE = {
    "scenario": "normal",
    "preview_calls": 0,
    "save_calls": 0,
    "log": [],
    "saved": None,
}

BASE_TIERS = [
    {"id": "t-1h", "tier_id": "t-1h", "name": "1 ч", "duration_seconds": 3600,
     "price_xtr": 100, "order": 0, "enabled": True},
    {"id": "t-6h", "tier_id": "t-6h", "name": "6 ч", "duration_seconds": 21600,
     "price_xtr": 300, "order": 1, "enabled": True},
    {"id": "t-day", "tier_id": "t-day", "name": "Сутки", "duration_seconds": 86400,
     "price_xtr": 500, "order": 2, "enabled": True},
    {"id": "t-week", "tier_id": "t-week", "name": "Неделя", "duration_seconds": 604800,
     "price_xtr": 1000, "order": 3, "enabled": True},
    {"id": "t-forever", "tier_id": "t-forever", "name": "Бессрочно",
     "duration_seconds": 0, "indefinite": True, "price_xtr": 5000, "order": 4,
     "enabled": True},
    {"id": "t-arch", "tier_id": "t-arch", "name": "Архив 30 дней",
     "duration_seconds": 2592000, "price_xtr": 700, "order": 5, "enabled": False},
]


def tiers_current():
    with LOCK:
        if STATE["saved"] and STATE["saved"].get("tiers"):
            return [dict(t) for t in STATE["saved"]["tiers"]]
        return [dict(t) for t in BASE_TIERS]


def tier_payload(t):
    row = dict(t)
    row.setdefault("price_xtr", 0)
    row.setdefault("effective_price_xtr", row["price_xtr"])
    row["effective_free"] = row["effective_price_xtr"] == 0
    row.setdefault("free_reason", "free_upto" if row["effective_free"] else "")
    row.setdefault("available", row.get("enabled", True) is not False)
    row.setdefault("selectable", row.get("enabled", True) is not False)
    return row


def long_actions():
    saved = (STATE["saved"] or {}).get("long") or {}
    rows = [
        {"key": "mute", "title": "Мут", "mode": "free_upto", "free_upto_seconds": 21600},
        {"key": "temp_ban", "title": "Бан", "mode": "tiers", "free_upto_seconds": None},
        {"key": "delete_new_messages", "title": "Удаление новых сообщений",
         "mode": "free", "free_upto_seconds": None},
        {"key": "media_restrict", "title": "Запрет медиа", "mode": "disabled",
         "free_upto_seconds": None},
    ]
    for r in rows:
        if r["key"] in saved:
            r["mode"] = saved[r["key"]].get("mode", r["mode"])
            if r["mode"] == "free_upto":
                r["free_upto_seconds"] = saved[r["key"]].get(
                    "free_upto_seconds", r["free_upto_seconds"])
        r.update({
            "kind": "duration", "duration_policy": "tiers",
            "pricing_mode": r["mode"], "pricing_source": "global_action",
            "pricing_issue": None, "price_state": "configured",
            "price_xtr": None, "tiers": [], "enabled": True,
            "availability": {"state": "available", "reasons": []},
        })
    return rows


def one_shot_actions():
    saved = (STATE["saved"] or {}).get("one") or {}
    rows = [
        {"key": "unmute", "title": "Снятие мута", "price_xtr": 0,
         "price_state": "configured"},
        {"key": "unban", "title": "Разбан", "price_xtr": 0,
         "price_state": "configured"},
        {"key": "kick", "title": "Кик", "price_xtr": 7, "price_state": "configured"},
        {"key": "delete_message", "title": "Удаление одного сообщения",
         "price_xtr": None, "price_state": "unset"},
        {"key": "media_allow", "title": "Снятие запрета медиа", "price_xtr": 0,
         "price_state": "configured"},
    ]
    for r in rows:
        if r["key"] in saved:
            r["price_xtr"] = saved[r["key"]].get("price_xtr", r["price_xtr"])
            r["price_state"] = "configured"
        r.update({
            "kind": "one_shot", "duration_policy": "fixed_only",
            "needs_action_price": r["price_state"] != "configured",
            "pricing_mode": "fixed" if r["price_state"] == "configured" else "inherit",
            "pricing_source": "global_action", "pricing_issue": None,
            "enabled": True, "availability": {"state": "available", "reasons": []},
        })
    return rows


def moderation_product(catalog=False):
    tiers = [tier_payload(t) for t in tiers_current()]
    product = {
        "key": "moderation", "title": "Модерация",
        "summary": "Действия в отношении участников",
        "scope": "global", "scope_label": "Во всех чатах",
        "enabled": True, "enabled_source": "global_product",
        "pricing_mode": "tiers", "pricing_source": "global_product",
        "pricing_issue": None, "inherits": False,
        "price_state": "configured", "price_xtr": None,
        "price_label": "Тарифы", "storefront_price_label": "от 100 ★",
        "price_semantics": "tiers",
        "tiers_supported": True, "supports_indefinite": True,
        "revision": 41, "config_revision": 41,
        "updated_at": "2026-12-11T10:00:00Z",
        "has_tiers": True, "tier_count": len(tiers), "tiers": tiers,
        "default_tier_duration": 86400,
        "availability": {"state": "available", "reasons": [],
                         "reason_labels": []},
        "executor_available": True, "purchasable": True,
        "can_edit": True, "requires_action": True,
        "requires_target": True,
        "moderation": {
            "shared_tiers": tiers,
            "long_actions": long_actions(),
            "one_shot_actions": one_shot_actions(),
            "indefinite_blocked": False,
            "indefinite_conflict": None,
            "allow_admin_moderation": False,
            "admin_moderation_scope_supported": False,
            "can_edit_admin_moderation": False,
        },
        "actions": long_actions() + one_shot_actions(),
    }
    if catalog:
        product.pop("actions", None)
    return product


def storefront_product():
    sc = STATE["scenario"]
    product = moderation_product(catalog=True)
    if sc == "store_legacy_free":
        product["pricing_mode"] = "free"
        product["storefront_price_label"] = "Бесплатно"
        product["price_state"] = "configured"
        product["price_xtr"] = 0
        product["has_tiers"] = False
        product["tiers"] = []
    elif sc == "store_empty":
        product["pricing_mode"] = "free"
        product["storefront_price_label"] = "Бесплатно"
        product["price_state"] = "configured"
        product["price_xtr"] = 0
        product["has_tiers"] = False
        product["tiers"] = []
        product["moderation"]["shared_tiers"] = []
    return product


def catalog_payload():
    return {
        "ok": True, "currency": "XTR", "chat_id": None,
        "catalog_version": "fixture-1",
        "updated_at": "2026-12-11T10:00:00Z",
        "is_global_admin": True, "owner_privilege": True,
        "checkout": {"state": "open", "paid": True, "free": True, "admin_bypass": True, "reason": None, "message": ""},
        "auction": {"enabled": False},
        "products": [storefront_product()],
    }


def overview_payload():
    return {
        "ok": True,
        "scope": {"updated_at": "2026-12-11T10:00:00Z", "revision": 41},
        "kpi": {"orders_today": 0, "revenue_today": 0, "active": 0},
        "finance": {"net_xtr": 0, "refunds": 0},
        "orders": [],
        "products": [moderation_product()],
        "settings": {},
        "emergency": {"global": False, "chat": False},
    }


def preview_payload(body, stale_mark=False):
    action_key = body.get("action_key") or "mute"
    seconds = int(body.get("free_upto_seconds") or 0)
    rows = []
    sc = STATE["scenario"]
    for t in (body.get("tiers") or []):
        dur = t.get("duration_seconds")
        price = t.get("price_xtr")
        try:
            price = int(price or 0)
        except (TypeError, ValueError):
            price = 0
        enabled = t.get("enabled", True) is not False
        free = enabled and dur is not None and int(dur) <= seconds
        eff = 0 if free else price
        if stale_mark:
            # Only the slow first response claims another price.
            eff = eff + 111
        row = {
            "id": t.get("id"), "tier_id": t.get("tier_id") or t.get("id"),
            "name": t.get("name") or "Тариф",
            "duration_seconds": dur,
            "indefinite": bool(t.get("indefinite")) or dur in (0, None),
            "price_xtr": price, "effective_price_xtr": eff,
            "effective_free": eff == 0, "enabled": enabled,
            "available": enabled, "selectable": enabled,
            "order": t.get("order"),
        }
        rows.append(row)
    return {
        "ok": True,
        "action": {"key": action_key, "pricing_mode": "free_upto",
                   "pricing_issue": None, "price_state": "configured",
                   "free_upto_seconds": seconds},
        "shared_tiers": rows,
    }


def log(entry):
    with LOCK:
        STATE["log"].append(entry)
    print(json.dumps(entry, ensure_ascii=False), flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, payload, ctype="application/json; charset=utf-8",
              extra_headers=None):
        if isinstance(payload, bytes):
            raw = payload
        elif isinstance(payload, str):
            raw = payload.encode()
        else:
            raw = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw.decode()) if raw else {}
        except Exception:
            return {"_raw": raw.decode(errors="replace")}

    def _abort_connection(self):
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.connection.close()
        except OSError:
            pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/__scenario":
            name = urllib.parse.parse_qs(parsed.query).get("name", ["normal"])[0]
            with LOCK:
                STATE["scenario"] = name
                STATE["preview_calls"] = 0
                STATE["save_calls"] = 0
            return self._send(200, {"ok": True, "scenario": name})
        if path == "/__reset":
            with LOCK:
                STATE.update({"scenario": "normal", "preview_calls": 0,
                              "save_calls": 0, "log": [], "saved": None})
            return self._send(200, {"ok": True})
        if path == "/__log":
            with LOCK:
                return self._send(200, {"scenario": STATE["scenario"],
                                        "log": list(STATE["log"]),
                                        "saved": STATE["saved"]})
        if path == "/":
            path = "/index.html"
        if path == "/index.html":
            html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
            html = html.replace("__APP_VERSION__", "qa-harness")
            boot = (
                "<script>try{sessionStorage.setItem('adminbot.initData',"
                "'query_id=AAHqa&user=%7B%22id%22%3A1%2C%22first_name%22%3A%22QA%22%7D&auth_date=1&hash=fake');}"
                "catch(e){}</script>\n"
            )
            marker = '<script src="/static/vendor/telegram-web-app.js"></script>'
            html = html.replace(marker, boot + marker)
            return self._send(200, html, "text/html; charset=utf-8")
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            fpath = os.path.normpath(os.path.join(WEB, "static", rel))
            if not fpath.startswith(os.path.join(WEB, "static")):
                return self._send(403, {"detail": "forbidden"})
            return self._send_file(fpath)
        if path in ("/app.js", "/web/app.js"):
            return self._send_file(os.path.join(WEB, "app.js"), "text/javascript")
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if path.startswith("/api/"):
            return self._api_get(path, parsed)
        return self._send(404, {"detail": "not found"})

    def _send_file(self, fpath, ctype=None):
        if not os.path.isfile(fpath):
            return self._send(404, {"detail": "not found"})
        if ctype is None:
            ext = os.path.splitext(fpath)[1].lower()
            ctype = {
                ".js": "text/javascript", ".css": "text/css",
                ".png": "image/png", ".woff2": "font/woff2",
                ".woff": "font/woff", ".ttf": "font/ttf",
                ".svg": "image/svg+xml", ".json": "application/json",
                ".map": "application/json",
            }.get(ext, "application/octet-stream")
        with open(fpath, "rb") as fh:
            data = fh.read()
        raw = self.wfile
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        raw.write(data)

    def _api_get(self, path, parsed):
        sc = STATE["scenario"]
        if path == "/api/me":
            return self._send(200, {
                "telegram_id": 1, "name": "QA Harness", "role_name": "admin",
                "is_global_admin": True, "permissions": {"wildcard": True},
            })
        if path == "/api/access/me":
            return self._send(200, {
                "is_global_admin": True, "permissions": {"wildcard": True},
                "roles": ["admin"], "chats": [],
            })
        if path == "/api/access/chats":
            return self._send(200, [])
        if path == "/api/config":
            return self._send(200, {"items": [], "groups": [], "modules": [],
                                    "updated_at": "2026-12-11T10:00:00Z"})
        if path == "/api/config/keys/status":
            return self._send(200, {"keys": []})
        if path == "/api/config/overrides-map":
            return self._send(200, {"overrides": []})
        if path == "/api/shop/catalog":
            return self._send(200, catalog_payload())
        if path == "/api/shop/orders":
            return self._send(200, {"ok": True, "orders": []})
        if path == "/api/shop/balance":
            return self._send(200, {"ok": True, "credits": 0,
                                    "credits_available": True,
                                    "free": {"available": False,
                                             "status": "unknown"},
                                    "note": ""})
        if path == "/api/shop/admin/overview":
            return self._send(200, overview_payload())
        if path == "/api/shop/admin":
            return self._send(200, {"ok": True, "products": [moderation_product()]})
        if path == "/api/oversight/summary":
            return self._send(200, {"ok": True, "cards": [], "summary": {}})
        if path == "/api/info":
            return self._send(200, {"ok": True, "version": "qa-harness"})
        if path == "/api/access/effective":
            return self._send(200, {"ok": True, "permissions": {"wildcard": True}})
        # Unknown endpoints: neutral empty object (not a fake success in the
        # product code paths under test).
        return self._send(200, {})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_body()
        sc = STATE["scenario"]
        if path == "/api/shop/admin/moderation/effective-preview":
            with LOCK:
                STATE["preview_calls"] += 1
                call = STATE["preview_calls"]
            entry = {"ts": round(time.time(), 3), "path": path,
                     "scenario": sc, "call": call, "body": body}
            if sc == "network":
                entry["result"] = "connection-abort"
                log(entry)
                return self._abort_connection()
            if sc == "timeout" and call == 1:
                entry["result"] = "sleep-16s"
                log(entry)
                time.sleep(16.0)
                return self._send(200, preview_payload(body))
            if sc == "preview422":
                entry["result"] = "422 invalid_tiers"
                log(entry)
                return self._send(422, {"detail": {"code": "invalid_tiers"}})
            if sc == "empty":
                entry["result"] = "200 empty grid"
                log(entry)
                payload = preview_payload(body)
                payload["shared_tiers"] = []
                return self._send(200, payload)
            if sc == "stale" and call == 1:
                payload = preview_payload(body, stale_mark=True)
                entry["result"] = "200 slow stale (+111)"
                entry["resp_week"] = next(
                    (r["effective_price_xtr"] for r in payload["shared_tiers"]
                     if r["id"] == "t-week"), None)
                log(entry)
                time.sleep(1.6)
                payload["_fixture"] = "stale-slow"
                return self._send(200, payload)
            if sc == "stale":
                payload = preview_payload(body)
                entry["result"] = "200 fresh"
                entry["resp_week"] = next(
                    (r["effective_price_xtr"] for r in payload["shared_tiers"]
                     if r["id"] == "t-week"), None)
                log(entry)
                time.sleep(0.1)
                payload["_fixture"] = "fresh"
                return self._send(200, payload)
            entry["result"] = "200"
            log(entry)
            time.sleep(0.2)
            return self._send(200, preview_payload(body))
        if path == "/api/shop/admin/catalog/moderation":
            with LOCK:
                STATE["save_calls"] += 1
                call = STATE["save_calls"]
            entry = {"ts": round(time.time(), 3), "path": path,
                     "scenario": sc, "call": call, "body": body}
            if sc == "save_422":
                entry["result"] = "422 tier_invalid"
                log(entry)
                return self._send(422, {"detail": {
                    "code": "tier_invalid", "tier_id": "t-week",
                    "field": "price",
                    "message": "Максимальная цена — 1 000 000 Stars."}})
            # Apply the draft so a successful save is observable on reopen.
            pricing = body.get("pricing") or {}
            tiers = []
            for t in (pricing.get("tiers") or []):
                tiers.append({
                    "id": t.get("id"), "tier_id": t.get("id"),
                    "name": t.get("name"), "duration_seconds": t.get("duration_seconds"),
                    "indefinite": bool(t.get("indefinite")),
                    "price_xtr": t.get("price_xtr"), "order": t.get("order"),
                    "enabled": t.get("enabled", True),
                })
            ap = body.get("action_pricing") or {}
            long_saved = {}
            one_saved = {}
            for k, v in ap.items():
                if "price_xtr" in v:
                    one_saved[k] = v
                else:
                    long_saved[k] = v
            with LOCK:
                STATE["saved"] = {"tiers": tiers, "long": long_saved,
                                  "one": one_saved}
            entry["result"] = "200 saved"
            log(entry)
            time.sleep(1.2)  # prove success appears only after the response
            return self._send(200, {"ok": True})
        if path.startswith("/api/"):
            log({"ts": round(time.time(), 3), "path": path, "scenario": sc,
                 "body": body, "result": "200 generic"})
            return self._send(200, {"ok": True})
        return self._send(404, {"detail": "not found"})


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"harness listening on http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()
