#!/usr/bin/env python3
"""SHOP-VISUAL-ADMIN-TMA-01 — rendered shop admin/Mini App review harness.

Serves the real ``web/index.html`` + ``web/static/*`` from this worktree and
stubs only ``/api/*`` with deterministic shop fixtures (accepted UI payload
shapes).  This is a visual contract probe, not production acceptance: the
backend, prices, ACL and payment semantics are not exercised here.

Run: /scratch/oc-abvenv/bin/python evidence/shop-visual-admin-tma/harness/render_shop.py
"""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
os.chdir(REPO)
if REPO not in sys.path:
    sys.path.insert(0, REPO)
TOOLS = os.path.join(REPO, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import ui_round1025_matrix as M  # noqa: E402

OUT = os.environ.get("SHOP_VISUAL_OUT") or os.path.join(
    REPO, "evidence", "shop-visual-admin-tma")
SHOTS = os.path.join(OUT, "shots")
os.makedirs(SHOTS, exist_ok=True)
PORT = 8821

FIXTURE = {"orders": None, "catalog_error": False, "admin_error": False,
           "emergency": None}
CHAT_ID = -1005778012842
OTHER_CHAT = -1001234567890


# ─── fixtures (accepted payload shapes) ────────────────────────────────────
def _tier(tid, name, seconds, price, *, indefinite=False, enabled=True,
          available=True):
    return {
        "id": tid, "tier_id": tid, "name": name, "label": name,
        "duration_seconds": None if indefinite else seconds,
        "indefinite": indefinite,
        "price_xtr": price, "effective_price_xtr": price,
        "effective_free": price == 0,
        "price_label": "Бесплатно" if price == 0 else f"{price} ★",
        "enabled": enabled, "available": available, "selectable": enabled and available,
    }


SHARED_TIERS = [
    _tier("t-30m", "30 минут", 1800, 10),
    _tier("t-1h", "1 час", 3600, 25),
    _tier("t-24h", "24 часа", 86400, 75),
]


def _product(key, title, *, pricing_mode="fixed", price_xtr=0, price_label=None,
             storefront=None, tiers=None, has_tiers=False, scope="chat",
             executor=True, enabled=True, availability=None,
             requires_vote=False, vote_ready=None, moderation=None,
             extra=None):
    price_state = "configured"
    payload = {
        "key": key, "title": title, "summary": "",
        "scope": scope,
        "scope_label": "Во всех чатах" if scope == "global" else "В выбранном чате",
        "slot": "user", "directives": [],
        "min_duration_seconds": 0, "max_duration_seconds": None,
        "default_duration_seconds": 3600,
        "requires_vote": requires_vote,
        "requires_target": key in ("moderation", "personality_vote",
                                   "image_generation"),
        "requires_prompt": key == "image_generation",
        "enabled": enabled, "enabled_source": "chat",
        "pricing_mode": pricing_mode, "pricing_source": "chat_product",
        "pricing_issue": None,
        "inherits": False,
        "price_state": price_state,
        "price_xtr": None if has_tiers else price_xtr,
        "price_label": price_label or (
            "Бесплатно" if price_xtr == 0 and not has_tiers else f"{price_xtr} ★"),
        "storefront_price_label": storefront or (
            "Бесплатно" if price_xtr == 0 and not has_tiers else f"{price_xtr} ★"),
        "price_semantics": "free" if price_xtr == 0 and not has_tiers else "paid",
        "enabled_mode": "on" if enabled else "off",
        "tiers_supported": bool(tiers) or key in ("personality", "moderation"),
        "supports_indefinite": key == "moderation",
        "revision": "rev-1", "config_revision": "rev-1",
        "updated_at": "2026-12-12T10:00:00Z",
        "has_tiers": has_tiers, "tier_count": len(tiers or []),
        "tier_min_xtr": min((t["price_xtr"] for t in (tiers or [])), default=None),
        "tier_max_xtr": max((t["price_xtr"] for t in (tiers or [])), default=None),
        "tiers": tiers or [],
        "default_tier_duration": (tiers[0]["duration_seconds"] if tiers else None),
        "availability": availability or {
            "state": "available", "reasons": [], "reason_labels": [],
            "runtime_checked": False,
            "vote_ready": (True if requires_vote else None),
            "voting": {"required": requires_vote,
                       "available": True if requires_vote else None,
                       "reasons": []},
            "note": "",
        },
        "executor_available": executor,
        "admin_run_available": executor,
        "purchasable": enabled and executor and (availability or {}).get(
            "state", "available") == "available",
        "local_pricing_override": True,
    }
    if requires_vote:
        payload["vote_ready"] = True if vote_ready is None else vote_ready
    if moderation:
        payload["moderation"] = moderation
    if extra:
        payload.update(extra)
    return payload


MODERATION = {
    "shared_tiers": copy.deepcopy(SHARED_TIERS),
    "long_actions": [
        {"key": "mute", "kind": "duration", "title": "Мут",
         "pricing_mode": "tiers", "pricing_source": "chat_action",
         "mode": "tiers", "enabled": True, "price_state": "configured"},
        {"key": "ban", "kind": "duration", "title": "Бан",
         "pricing_mode": "free_upto", "pricing_source": "chat_action",
         "mode": "free_upto", "free_upto_seconds": 3600,
         "enabled": True, "price_state": "configured"},
        {"key": "delete_new", "kind": "duration", "title": "Удаление новых сообщений",
         "pricing_mode": "tiers", "pricing_source": "global_action",
         "mode": "tiers", "enabled": True, "price_state": "configured"},
    ],
    "one_shot_actions": [
        {"key": "kick", "kind": "one_shot", "title": "Кик",
         "pricing_mode": "fixed", "pricing_source": "chat_action",
         "price_xtr": 15, "price_state": "configured", "enabled": True},
        {"key": "delete_message", "kind": "one_shot", "title": "Удаление сообщения",
         "pricing_mode": "free", "pricing_source": "chat_action",
         "price_xtr": 0, "price_state": "configured", "enabled": True},
    ],
    "allow_admin_moderation": False,
    "can_edit_admin_moderation": True,
    "admin_moderation_scope_supported": True,
    "indefinite_conflict": None,
}


def _products(chat_id=CHAT_ID):
    rows = [
        _product(
            "personality", "Личность",
            pricing_mode="tiers", has_tiers=True, tiers=copy.deepcopy(SHARED_TIERS),
            storefront="от 10 ★", price_label="от 10 ★",
        ),
        _product(
            "personality_vote", "Новая личность голосованием",
            pricing_mode="free", price_xtr=0, requires_vote=True,
        ),
        _product(
            "task", "Поручение", pricing_mode="fixed", price_xtr=15,
        ),
        _product(
            "moderation", "Модерация", pricing_mode="tiers", has_tiers=True,
            tiers=copy.deepcopy(SHARED_TIERS), storefront="от 10 ★",
            price_label="от 10 ★", requires_vote=True, moderation=copy.deepcopy(MODERATION),
        ),
        _product(
            "image_generation", "Генерация изображений", pricing_mode="fixed",
            price_xtr=0, scope="global",
        ),
        _product(
            "avatar", "Аватар", pricing_mode="fixed", price_xtr=30,
            executor=False,
            availability={"state": "unavailable",
                          "reasons": ["executor_missing"],
                          "reason_labels": ["исполнитель не подключён"],
                          "runtime_checked": False, "vote_ready": None,
                          "voting": {"required": False, "available": None,
                                     "reasons": []}, "note": ""},
        ),
    ]
    local = chat_id is not None
    for product in rows:
        product["pricing_source"] = ("chat_product" if local
                                     else "global_product")
        product["local_pricing_override"] = local
        product["enabled_source"] = "chat" if local else "global"
        moderation = product.get("moderation") or {}
        for group in ("long_actions", "one_shot_actions"):
            for action in moderation.get(group) or []:
                action["pricing_source"] = ("chat_action" if local
                                            else "global_action")
    return rows


ORDERS = [
    {"order_id": "o-1001", "product_key": "personality", "product_title": "Личность",
     "created_at": "2026-12-11T10:24:00+00:00", "duration_seconds": 3600,
     "indefinite": False, "status": "executing", "display_status": "executing",
     "status_tone": "ok", "status_label": "Выполняется", "amount_xtr": 25,
     "financial_state": "stars_paid", "refund_state": "none",
     "scope_label": "Тестовая", "buyer_user_id": 5885953495,
     "buyer_label": "@owner"},
    {"order_id": "o-1002", "product_key": "moderation", "product_title": "Модерация",
     "created_at": "2026-12-10T19:05:00+00:00", "duration_seconds": 86400,
     "indefinite": False, "status": "refund_pending",
     "display_status": "refund_pending", "status_tone": "warn",
     "status_label": "Возврат ожидает", "amount_xtr": 75,
     "financial_state": "stars_paid", "refund_state": "pending",
     "scope_label": "Тестовая", "buyer_user_id": 777777777,
     "buyer_label": "@buyer_maria"},
    {"order_id": "o-1003", "product_key": "image_generation",
     "product_title": "Генерация изображений",
     "created_at": "2026-12-09T12:40:00+00:00", "duration_seconds": None,
     "indefinite": False, "status": "delivered", "display_status": "delivered",
     "status_tone": "ok", "status_label": "Выполнено", "amount_xtr": 0,
     "financial_state": "zero_price", "refund_state": "none",
     "scope_label": "Весь бот", "buyer_user_id": 5885953495,
     "support": {"command": "/support o-1003"}},
    {"order_id": "o-1004", "product_key": "task", "product_title": "Поручение",
     "created_at": "2026-12-08T09:10:00+00:00", "duration_seconds": 7200,
     "indefinite": False, "status": "refund_confirmed",
     "display_status": "refund_confirmed", "status_tone": "muted",
     "status_label": "Возврат подтверждён", "amount_xtr": 15,
     "financial_state": "stars_paid", "refund_state": "confirmed",
     "scope_label": "Тестовая", "buyer_user_id": 777777777,
     "buyer_label": "Мария"},
]


def _overview(chat_id, products=None):
    if products is None:
        products = _products(chat_id)
    scope_title = ("Второй чат" if chat_id == OTHER_CHAT
                   else ("Тестовая" if chat_id else "Весь бот"))
    return {
        "ok": True, "currency": "XTR", "chat_id": chat_id,
        "catalog_version": "v-2026-12-12", "updated_at": "2026-12-12T10:00:00Z",
        "scope": {"kind": "chat" if chat_id else "global",
                  "chat_id": chat_id, "label": scope_title,
                  "can_edit": True, "can_access_chat": True,
                  "source": "chat" if chat_id else "global",
                  "updated_at": "2026-12-12T10:00:00Z", "revision": "rev-1"},
        "checkout": {"state": "open", "paid": True, "free": True},
        "products": products,
        "orders": [], "replacements": [], "orders_available": True,
        "orders_note": "",
        "actions": [{
            "id": "a-1", "title": "paid_directive", "kind": "task",
            "cancel_kind": "obligation", "state": "active",
            "scope_label": "Тестовая", "owner_user_id": 777777777,
            "owner_label": "@initiator",
            "can_cancel": True, "summary": "Отвечать Лёхе на латинском",
            "run_count": 3,
        }],
        "actions_available": True, "actions_note": "",
        "finance": {"available": True, "gross_xtr": 215, "refunds_xtr": 75,
                    "net_xtr": 140, "pending_refunds": 1,
                    "pending_refunds_xtr": 75, "confirmed_refunds": 1,
                    "paid_orders": 4, "free_orders": 1, "admin_runs": 2,
                    "operations": [
                        {"order_id": "o-1002", "amount_xtr": 75,
                         "state": "pending", "created_at": "2026-12-11T09:00:00Z"},
                    ],
                    "note": "Данные из журнала применения."},
        "kpi": {"revenue_xtr": 140, "purchases": 5, "free_orders": 1,
                "admin_runs": 2, "active_actions": 2, "refunds_xtr": 75,
                "note": ""},
        "emergency": {"scope_key": f"chat:{chat_id}" if chat_id else "global",
                      "scope_label": scope_title,
                      "global": {"available": True, "stopped": False,
                                 "generation": 2},
                      "chat": {"available": True, "stopped": False,
                               "generation": 3}},
        "settings": {
            "checkout": {"state": "open"},
            "payment_secret_configured": True,
            "context_provider_configured": True,
            "scope_mode": "chat" if chat_id else "global",
            "scope_label": scope_title,
            "native_panel": {"available": False},
            "voting": None,
            "image": {"pack_size": 12, "price_label": "50 ★", "free_daily": 2},
            "inheritance": {"catalog_scope": "chat" if chat_id else "global",
                            "local_override": bool(chat_id),
                            "source_label": "Настройки чата" if chat_id else "Глобальные настройки",
                            "catalog_note": "Цены и доступность ниже относятся к выбранной области.",
                            "chat_note": "Изменение чата не меняет глобальные настройки."},
            "executors": [
                {"key": "personality", "title": "Личность", "available": True},
                {"key": "avatar", "title": "Аватар", "available": False},
            ],
        },
        "note": "",
    }


def _menu_behavior(chat_id):
    return {
        "ok": True, "available": True, "scope": "chat" if chat_id else "global",
        "chat_id": chat_id,
        "tier_wait_seconds": 30, "idle_ttl_seconds": 120,
        "defaults": {"tier_wait_seconds": 30, "idle_ttl_seconds": 120},
        "inherited": False, "can_edit": True,
        "updated_at": "2026-12-12T10:00:00Z",
        "note": "",
    }


def _timers(chat_id):
    return {
        "ok": True, "available": True, "schema": "vote_timers/v1",
        "scope": "chat" if chat_id else "global", "chat_id": chat_id,
        "can_edit": True, "inherited": False,
        "updated_at": "2026-12-12T10:00:00Z",
        "chat_title": "Тестовая" if chat_id else "",
        "actions": [
            {"action": "mute", "kind": "long", "label": "Мут",
             "ranges": [[3600, 600], [86400, 1800], [None, 10800]],
             "indefinite": 21600, "inherited": False},
            {"action": "kick", "kind": "one_off", "label": "Кик",
             "vote_seconds": 3600, "inherited": False},
        ],
        "preview": [], "raw": {"global": None, "chat": None},
        "note": "Таймеры разрешает сервер.",
    }


def _votes(chat_id):
    return {
        "ok": True, "available": True, "scope": "chat" if chat_id else "global",
        "chat_id": chat_id,
        "items": [{
            "vote_id": "v-1", "kind": "moderation", "chat_id": chat_id,
            "chat_title": "Тестовая", "initiator_user_id": 111,
            "initiator_label": "@initiator", "action": "mute",
            "action_label": "Мут", "target_label": "@target",
            "duration_seconds": 86400, "duration_label": "1 д",
            "indefinite": False, "conditions": [],
            "question": "Замутить @target на сутки?",
            "proposal_text": "Замутить @target на сутки",
            "created_at": "2026-12-12T09:00:00Z",
            "closes_at": "2026-12-12T12:00:00Z", "remaining_seconds": 5400,
            "votes_for": 3, "votes_against": 1, "state": "active",
            "outcome": "pending", "state_label": "Идёт голосование",
            "price_xtr": 75, "financial_state": "stars_paid",
            "refund_state": "none", "poll_link": "https://t.me/c/5778012842/701",
        }],
    }


def _history(query):
    return {
        "ok": True, "available": True,
        "items": [{
            "vote_id": "v-h1", "proposal_text": "Замутить @target на сутки",
            "question": "Замутить @target на сутки?", "action_label": "Мут",
            "chat_title": "Тестовая", "initiator_label": "@initiator",
            "target_label": "@target", "created_at": "2026-12-11T09:00:00Z",
            "votes_for": 4, "votes_against": 0, "state": "accepted",
            "outcome": "passed", "state_label": "Принято",
            "duration_label": "1 д", "price_xtr": 75,
            "financial_state": "stars_paid", "refund_state": "none",
            "execution_ref": "grant-9", "failure_reason": "",
            "conditions": [],
        }],
        "total": 1, "limit": 25, "offset": 0, "has_more": False, "note": "",
    }


_STATE = None


def _fixture_state():
    global _STATE
    if _STATE is None:
        _STATE = {
            "products": {CHAT_ID: _products(CHAT_ID),
                         None: _products(None)},
            "menu": {CHAT_ID: _menu_behavior(CHAT_ID),
                     None: _menu_behavior(None)},
        }
    return _STATE


def _apply_product_save(key, chat_id, body):
    products = _fixture_state()["products"][chat_id]
    product = next((p for p in products if p["key"] == key), None)
    if product is None:
        return None
    if body.get("mode") == "inherit":
        product["local_pricing_override"] = False
        product["pricing_source"] = "global_product"
    else:
        product["local_pricing_override"] = chat_id is not None
        product["pricing_source"] = ("chat_product" if chat_id is not None
                                     else "global_product")
        pricing = body.get("pricing") or {}
        if pricing.get("mode") == "fixed":
            price = int(pricing.get("price_xtr") or 0)
            product["pricing_mode"] = "fixed"
            product["has_tiers"] = False
            product["tiers"] = []
            product["price_state"] = "configured"
            product["price_xtr"] = price
            product["price_label"] = ("Бесплатно" if price == 0
                                      else "%d ★" % price)
            product["storefront_price_label"] = product["price_label"]
            product["price_semantics"] = "free" if price == 0 else "paid"
        elif pricing.get("mode") == "tiers":
            rows = pricing.get("tiers") or []
            existing = {str(t.get("id")): t for t in product.get("tiers") or []}
            new_rows = []
            for index, row in enumerate(rows):
                old = existing.get(str(row.get("id"))) or {}
                seconds = row.get("duration_seconds")
                indefinite = bool(row.get("indefinite"))
                price = int(row.get("price_xtr") or 0)
                tid = str(row.get("id") or ("tier-new-%d" % index))
                new_rows.append({
                    "id": tid, "tier_id": tid,
                    "name": row.get("name") or "",
                    "label": row.get("name") or "",
                    "duration_seconds": None if indefinite else seconds,
                    "indefinite": indefinite,
                    "price_xtr": price, "effective_price_xtr": price,
                    "effective_free": price == 0,
                    "price_label": "Бесплатно" if price == 0 else "%d ★" % price,
                    "enabled": row.get("enabled") is not False,
                    "available": True,
                    "selectable": row.get("enabled") is not False,
                    "order": row.get("order", index),
                })
            product["pricing_mode"] = "tiers"
            product["has_tiers"] = True
            product["tiers"] = new_rows
            product["tier_count"] = len(new_rows)
            prices = [t["price_xtr"] for t in new_rows] or [0]
            product["tier_min_xtr"] = min(prices)
            product["tier_max_xtr"] = max(prices)
            low = min(prices)
            product["price_label"] = ("от %d ★" % low)
            product["storefront_price_label"] = ("от %d ★" % low)
            product["price_state"] = "configured"
            product["price_xtr"] = None
    product["revision"] = "rev-2"
    return product


def _parse_query(url):
    from urllib.parse import parse_qs, urlsplit
    return {k: v[-1] for k, v in parse_qs(urlsplit(url).query).items()}


def _api(route):
    headers = {k.lower(): v for k, v in (route.request.headers or {}).items()}
    return _api_payload(route.request.method.upper(),
                        route.request.url, headers,
                        route.request.post_data)


def _api_payload(method, url, headers, post_data):
    path = url.split("?")[0]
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
    if path.endswith("/api/shop/catalog"):
        if FIXTURE["catalog_error"]:
            return 503, {"detail": "store unavailable"}
        return 200, {"currency": "XTR",
                     "products": copy.deepcopy(
                         _fixture_state()["products"].get(chat_id)
                         or _fixture_state()["products"][None]),
                     "checkout": {"state": "open", "paid": True, "free": True,
                                  "admin_bypass": True}}
    if path.endswith("/api/shop/orders"):
        if FIXTURE["orders"] is not None:
            rows = copy.deepcopy(FIXTURE["orders"])
            return 200, {"ok": True, "orders": rows, "count": len(rows)}
        return 200, {"ok": True, "orders": copy.deepcopy(ORDERS), "count": len(ORDERS)}
    if path.endswith("/api/shop/balance"):
        return 200, {"ok": True, "credits": 12, "credits_available": True,
                     "free": {"available": True, "daily_remaining": 2,
                              "note": "2 бесплатные генерации в сутки"},
                     "note": ""}
    if path.endswith("/api/shop/admin/overview"):
        if FIXTURE["admin_error"]:
            return 503, {"detail": "admin overview unavailable"}
        products = copy.deepcopy(_fixture_state()["products"].get(chat_id)
                                 or _fixture_state()["products"][None])
        payload = _overview(chat_id, products)
        if FIXTURE["emergency"] is not None:
            payload["emergency"] = copy.deepcopy(FIXTURE["emergency"])
        return 200, payload
    if path.endswith("/api/shop/admin/orders"):
        return 200, {"ok": True, "orders": copy.deepcopy(ORDERS),
                     "count": len(ORDERS)}
    if "/api/shop/admin/orders/" in path:
        order_id = path.rsplit("/", 1)[-1]
        row = next((item for item in ORDERS
                    if item["order_id"] == order_id), None)
        if row is None:
            return 404, {"detail": "order not found"}
        detail = copy.deepcopy(row)
        detail.update({
            "has_payment": detail.get("financial_state") == "stars_paid",
            "can_refund": False,
            "history": [], "ledger": [], "quote": None,
            "refund": {"state": detail.get("refund_state", "none"),
                       "amount_xtr": None},
        })
        return 200, {"ok": True, "order": detail}
    if path.endswith("/api/shop/admin/votes"):
        return 200, _votes(chat_id)
    if path.endswith("/api/shop/admin/votes/history"):
        return 200, _history(_parse_query(url))
    if path.endswith("/api/shop/admin/menu-behavior") and method == "GET":
        return 200, copy.deepcopy(_fixture_state()["menu"].get(chat_id)
                                  or _fixture_state()["menu"][None])
    if path.endswith("/api/shop/admin/menu-behavior") and method == "POST":
        body = json.loads(post_data or "{}")
        payload = _fixture_state()["menu"].setdefault(chat_id,
                                               _menu_behavior(chat_id))
        payload.update({"tier_wait_seconds": int(body.get("tier_wait_seconds", 30)),
                        "idle_ttl_seconds": int(body.get("idle_ttl_seconds", 120)),
                        "updated_at": "2026-12-12T11:11:00Z"})
        return 200, copy.deepcopy(payload)
    if path.endswith("/api/shop/admin/vote-timers") and method == "GET":
        return 200, _timers(chat_id)
    if path.endswith("/api/shop/admin/vote-timers") and method == "POST":
        payload = _timers(chat_id)
        payload["updated_at"] = "2026-12-12T11:12:00Z"
        payload["note"] = "Таймеры сохранены."
        return 200, payload
    if "/api/shop/admin/catalog/" in path and method == "POST":
        key = path.rsplit("/", 1)[-1]
        body = json.loads(post_data or "{}")
        product = _apply_product_save(key, chat_id, body)
        return 200, {"ok": True, "product": product,
                     "scope": {"chat_id": chat_id, "updated_at": "2026-12-12T11:13:00Z",
                               "revision": "rev-2"}}
    if path.endswith("/api/config"):
        return 200, (M.CONFIG_STUB_CHAT if chat_id is not None else M.CONFIG_STUB)
    if path.endswith("/api/config/keys/status"):
        return 200, {"keys": []}
    for marker, payload in M.API_STUBS:
        if path.endswith(marker):
            return 200, payload
    return 200, {}


# ─── server ────────────────────────────────────────────────────────────────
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

    def _api_json(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        headers = {k.lower(): v for k, v in self.headers.items()}
        try:
            status, payload = _api_payload(method, self.path, headers, body)
        except Exception as exc:  # noqa: BLE001
            status, payload = 500, {"error": repr(exc)}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/api/"):
            return self._api_json("GET")
        return super().do_GET()

    def do_POST(self):  # noqa: N802
        if self.path.startswith("/api/"):
            return self._api_json("POST")
        self.send_error(405)


def _start_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


# ─── probe helpers ─────────────────────────────────────────────────────────
PROBE = r"""
(() => {
  const de = document.documentElement;
  const q = (s) => document.querySelector(s);
  const txt = (s) => (q(s)||{}).textContent?.replace(/\s+/g,' ').trim() || '';
  const rect = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
    return {x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height)}; };
  const over = [];
  document.querySelectorAll('[data-shop-page] *').forEach((el) => {
    const b = el.getBoundingClientRect();
    if (b.width && b.height && (b.right > window.innerWidth + 1 || b.left < -1)) {
      over.push({tag: el.tagName, cls: (el.className||'').toString().slice(0,60),
                 text: (el.textContent||'').replace(/\s+/g,' ').trim().slice(0,50),
                 right: Math.round(b.right), left: Math.round(b.left)});
    }
  });
  return {
    vw: window.innerWidth, vh: window.innerHeight,
    scrollWidth: de.scrollWidth,
    horizontalOverflow: de.scrollWidth > window.innerWidth + 1,
    overflowNodes: over.slice(0, 12),
    title: txt('[data-shop-page] .shop-head__title'),
    sub: txt('[data-shop-page] .shop-head__sub'),
    cards: [...document.querySelectorAll('[data-shop-product]')].map((c) => ({
      key: c.getAttribute('data-shop-product'),
      title: (c.querySelector('.shop-card__title')||{}).textContent?.trim(),
      price: (c.querySelector('.shop-card__price')||{}).textContent?.trim(),
      desc: (c.querySelector('.shop-card__desc')||{}).textContent?.replace(/\s+/g,' ').trim(),
      status: (c.querySelector('[data-shop-availability]')||{}).textContent?.replace(/\s+/g,' ').trim(),
      tiers: [...c.querySelectorAll('[data-shop-card-tier]')].map((t)=>t.textContent.replace(/\s+/g,' ').trim()),
      rect: rect(c),
    })),
    tabs: [...document.querySelectorAll('[data-shop-page] .shop-tab')].map((t)=>({
      text: t.textContent.replace(/\s+/g,' ').trim(), active: t.classList.contains('is-active')})),
    kpis: [...document.querySelectorAll('.shop-kpi')].map((k)=>k.textContent.replace(/\s+/g,' ').trim()),
    rows: [...document.querySelectorAll('[data-shop-admin-product]')].map((r)=>r.textContent.replace(/\s+/g,' ').trim()),
    states: [...document.querySelectorAll('.shop-state')].map((s)=>s.textContent.replace(/\s+/g,' ').trim()),
    modalTitle: txt('.shop-modal__title'),
    modalText: (q('.shop-modal__body')||{}).innerText || '',
    summary: [...document.querySelectorAll('[data-shop-summary] > div')].map((d)=>d.textContent.replace(/\s+/g,' ').trim()),
    cta: txt('[data-shop-confirm]'),
    emergency: txt('[data-shop-admin-emergency]'),
    menuScope: txt('[data-shop-menu-scope]'),
    menuReadonly: !!q('[data-shop-menu-readonly]'),
    inheritanceNote: txt('.shop-note--muted'),
    buttons: [...document.querySelectorAll('[data-shop-page] button')].map((b)=>({
      text: b.textContent.replace(/\s+/g,' ').trim(), rect: rect(b),
      disabled: !!b.disabled})).filter((b)=>b.text),
    focusables: [...document.querySelectorAll('[data-shop-page] button, [data-shop-page] a, [data-shop-page] input, [data-shop-page] select, [data-shop-page] textarea')].length,
  };
})()
"""


def _run(browser, name, width, height, mobile, actions):
    result = {"viewport": {"width": width, "height": height, "mobile": mobile},
              "checks": {}, "failures": [], "console": []}
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=mobile, has_touch=mobile,
                              device_scale_factor=1)
    ctx.add_init_script(M.TMA_STUB)
    ctx.add_init_script(
        "() => localStorage.setItem('adminbot.active_chat_id', '%s')" % CHAT_ID)
    ctx.route("**/api/**", lambda route: _fulfill(route, result))
    page = ctx.new_page()
    page.on("console", lambda m: result["console"].append(
        "%s: %s" % (m.type, m.text[:200])) if m.type == "error" else None)
    page.on("pageerror", lambda e: result["failures"].append(
        "pageerror: " + str(e)[:300]))
    try:
        page.goto("http://127.0.0.1:%d/web/index.html#/shop" % PORT,
                  wait_until="load")
        page.wait_for_selector("[data-shop-page]", timeout=20000)
        page.wait_for_timeout(400)
        actions(page, result, name)
    except Exception as exc:  # noqa: BLE001
        result["failures"].append("scenario: " + str(exc)[:400])
    finally:
        result["shots"] = []
        for key, path in _pending_shots(page, name):
            try:
                page.screenshot(path=path, full_page=False)
                result["shots"].append(path)
            except Exception as exc:  # noqa: BLE001
                result["failures"].append("shot %s: %s" % (key, str(exc)[:120]))
        ctx.close()
    return result


def _fulfill(route, result):
    try:
        status, payload = _api(route)
    except Exception as exc:  # noqa: BLE001
        result["failures"].append("api %s: %r" % (route.request.url, exc))
        status, payload = 500, {"error": str(exc)}
    route.fulfill(status=status, content_type="application/json",
                  body=json.dumps(payload, ensure_ascii=False))


def _pending_shots(page, name):
    for key, path in _SHOT_QUEUE:
        yield key, path
    _SHOT_QUEUE.clear()


_SHOT_QUEUE = []


def _shot(page, key):
    path = os.path.join(SHOTS, key + ".png")
    page.screenshot(path=path, full_page=False)
    return path


def _state(page, result, key):
    result["checks"][key] = page.evaluate(PROBE)


def _scenario_storefront(page, result, name):
    _state(page, result, "store")
    _shot(page, name + "-store")
    # Purchases / active tabs
    page.click("[data-shop-tab='orders']")
    page.wait_for_timeout(300)
    _state(page, result, "orders")
    _shot(page, name + "-orders")
    page.click("[data-shop-tab='active']")
    page.wait_for_timeout(300)
    _state(page, result, "active")
    _shot(page, name + "-active")
    # Open paid tier product checkout
    page.click("[data-shop-tab='store']")
    page.wait_for_selector("[data-shop-product='personality']")
    page.click("[data-shop-product='personality']")
    page.wait_for_selector("[data-shop-checkout]")
    page.wait_for_timeout(300)
    _state(page, result, "checkout")
    _shot(page, name + "-checkout")
    tiers = page.query_selector_all("[data-shop-tier]")
    if len(tiers) >= 2:
        tiers[1].click()
        page.wait_for_timeout(200)
        _state(page, result, "checkout_tier2")
    # Explicit 0 Stars is free, so the paid checkout must not appear.
    page.click("[data-shop-checkout] .shop-modal__close")
    page.wait_for_timeout(200)
    page.click("[data-shop-product='image_generation']")
    page.wait_for_selector("[data-shop-checkout]")
    page.wait_for_timeout(300)
    _state(page, result, "checkout_free")
    _shot(page, name + "-checkout-free")
    free_cta = page.inner_text("[data-shop-confirm]")
    if "Получить бесплатно" not in free_cta:
        result["failures"].append(
            "explicit 0 Stars product CTA is %r, expected free" % free_cta)
    if page.query_selector("[data-shop-checkout-blocked]"):
        result["failures"].append("explicit 0 Stars checkout is blocked")
    # moderation intake checkout
    page.click("[data-shop-checkout] .shop-modal__close")
    page.wait_for_timeout(200)
    page.click("[data-shop-product='moderation']")
    page.wait_for_selector("[data-shop-checkout]")
    page.wait_for_timeout(300)
    _state(page, result, "checkout_moderation")
    _shot(page, name + "-checkout-moderation")
    # Unavailable product: the blocking reason must be a visible error note.
    page.click("[data-shop-checkout] .shop-modal__close")
    page.wait_for_timeout(200)
    page.click("[data-shop-product='avatar']")
    page.wait_for_selector("[data-shop-checkout]")
    page.wait_for_timeout(300)
    _state(page, result, "checkout_unavailable")
    _shot(page, name + "-checkout-unavailable")
    if not page.query_selector("[data-shop-checkout-blocked].shop-note--err"):
        result["failures"].append(
            "unavailable checkout reason is not rendered as an error note")
    if "недоступна" not in page.inner_text("[data-shop-confirm]").lower():
        result["failures"].append(
            "unavailable checkout CTA does not say unavailable")


def _scenario_admin(page, result, name):
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-tab='products']")
    page.wait_for_timeout(400)
    _state(page, result, "admin_products")
    _shot(page, name + "-admin-products")
    page.click("[data-shop-admin-product='task'] [data-shop-admin-test]")
    page.wait_for_selector("[data-shop-checkout]")
    page.wait_for_timeout(350)
    _state(page, result, "admin_checkout")
    _shot(page, name + "-admin-checkout")
    if not page.query_selector("[data-shop-admin-banner]"):
        result["failures"].append("admin run banner missing")
    admin_cta = page.inner_text("[data-shop-confirm]")
    if "бесплатно" not in admin_cta.lower():
        result["failures"].append(
            "admin run CTA is %r, expected free" % admin_cta)
    page.click("[data-shop-checkout] .shop-modal__close")
    page.wait_for_timeout(250)
    # editor for personality (tiers)
    page.click("[data-shop-admin-product='personality'] .shop-table__actions button")
    page.wait_for_selector("[data-shop-admin-editor]")
    page.wait_for_timeout(400)
    _state(page, result, "admin_editor_personality")
    _shot(page, name + "-admin-editor-personality")
    page.click("[data-shop-admin-cancel]")
    page.wait_for_timeout(200)
    # moderation editor
    page.click("[data-shop-admin-product='moderation'] .shop-table__actions button")
    page.wait_for_selector("[data-shop-admin-editor]")
    page.wait_for_timeout(500)
    _state(page, result, "admin_editor_moderation")
    _shot(page, name + "-admin-editor-moderation")
    page.click("[data-shop-admin-cancel]")
    page.wait_for_timeout(200)
    # actions / stop
    page.click("[data-shop-admin-tab='orders']")
    page.wait_for_timeout(400)
    _state(page, result, "admin_orders")
    _shot(page, name + "-admin-orders")
    orders_text = page.inner_text("[data-shop-admin-orders]")
    if "покупатель @buyer_maria" not in orders_text:
        result["failures"].append(
            "admin orders: another buyer label missing in %r" % orders_text)
    if "покупатель вы" not in orders_text:
        result["failures"].append(
            "admin orders: own buyer label missing in %r" % orders_text)
    page.click("[data-shop-admin-order='o-1002']")
    page.wait_for_selector("[data-shop-admin-order-detail='o-1002']")
    page.wait_for_timeout(200)
    detail_text = page.inner_text("[data-shop-admin-order-detail='o-1002']")
    if "@buyer_maria" not in detail_text:
        result["failures"].append(
            "admin order detail: buyer label missing in %r" % detail_text)
    _state(page, result, "admin_order_detail")
    _shot(page, name + "-admin-order-detail")
    page.click("[data-shop-admin-tab='votes']")
    page.wait_for_timeout(400)
    _state(page, result, "admin_votes")
    _shot(page, name + "-admin-votes")
    page.click("[data-shop-admin-tab='actions']")
    page.wait_for_selector("[data-shop-admin-emergency]")
    page.wait_for_timeout(250)
    _state(page, result, "admin_actions")
    _shot(page, name + "-admin-actions")
    actions_text = page.inner_text("[data-shop-admin-actions]")
    if "@initiator" not in actions_text:
        result["failures"].append(
            "admin actions: initiator label missing in %r" % actions_text)
    # settings (chat/global inheritance)
    page.click("[data-shop-admin-tab='settings']")
    page.wait_for_selector("[data-shop-menu-behavior]")
    page.wait_for_timeout(500)
    _state(page, result, "admin_settings")
    _shot(page, name + "-admin-settings")
    # finance and history
    page.click("[data-shop-admin-tab='finance']")
    page.wait_for_timeout(250)
    _state(page, result, "admin_finance")
    page.click("[data-shop-admin-tab='history']")
    page.wait_for_timeout(400)
    _state(page, result, "admin_history")
    _shot(page, name + "-admin-history")
    if not DEEP_DONE[0] and name.startswith("desktop-1440"):
        DEEP_DONE[0] = True
        _deep_admin_roundtrip(page, result, name)


def _scenario_states(page, result, name):
    """Empty and error states on the real rendered surface."""
    FIXTURE["orders"] = []
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=15000)
    page.click("[data-shop-tab='orders']")
    page.wait_for_selector("[data-shop-orders-empty]", timeout=15000)
    _state(page, result, "orders_empty")
    _shot(page, name + "-orders-empty")
    FIXTURE["orders"] = None

    FIXTURE["catalog_error"] = True
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-error]", timeout=15000)
    _state(page, result, "store_error")
    _shot(page, name + "-store-error")
    FIXTURE["catalog_error"] = False

    FIXTURE["admin_error"] = True
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=15000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-error]", timeout=15000)
    _state(page, result, "admin_error")
    _shot(page, name + "-admin-error")
    FIXTURE["admin_error"] = False


def _open_emergency(page):
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=15000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-tab='actions']", timeout=15000)
    page.click("[data-shop-admin-tab='actions']")
    page.wait_for_selector("[data-shop-admin-emergency]", timeout=15000)
    page.wait_for_timeout(250)


def _scenario_emergency(page, result, name):
    """Emergency switch: confirmed running/stopped and honest unknown states."""
    cases = (
        ("running",
         {"available": True, "stopped": False, "generation": 3},
         "работает", False, True, False),
        ("stopped",
         {"available": True, "stopped": True, "generation": 4},
         "остановлено", True, False, False),
        ("unavailable",
         {"available": False, "stopped": None, "generation": None,
          "note": "Состояние аварийной остановки недоступно: хранилище "
                  "управления не подключено."},
         "состояние недоступно", True, True, True),
        ("unknown",
         {"available": True, "stopped": None, "generation": None},
         "состояние неизвестно", True, True, True),
        ("missing-generation",
         {"available": True, "stopped": False, "generation": None},
         "работает", True, True, True),
    )
    for key, chat_state, label, stop_disabled, resume_disabled, note_expected in cases:
        FIXTURE["emergency"] = {
            "scope_key": "chat:%s" % CHAT_ID,
            "scope_label": "Тестовая",
            "global": {"available": True, "stopped": False, "generation": 1},
            "chat": chat_state,
        }
        _open_emergency(page)
        text = page.inner_text("[data-shop-admin-emergency]")
        if label not in text:
            result["failures"].append(
                "%s: emergency label %r missing in %r" % (key, label, text))
        if key in ("unavailable", "unknown") and "работает" in text:
            result["failures"].append(
                "%s: unknown switch is called working: %r" % (key, text))
        stop = page.query_selector("[data-shop-admin-stop]")
        resume = page.query_selector("[data-shop-admin-resume]")
        if stop is None or resume is None:
            result["failures"].append("%s: emergency buttons missing" % key)
        else:
            if stop.is_disabled() != stop_disabled:
                result["failures"].append(
                    "%s: stop disabled=%r, expected %r"
                    % (key, stop.is_disabled(), stop_disabled))
            if resume.is_disabled() != resume_disabled:
                result["failures"].append(
                    "%s: resume disabled=%r, expected %r"
                    % (key, resume.is_disabled(), resume_disabled))
        note = page.query_selector("[data-shop-emergency-note]")
        if note_expected and note is None:
            result["failures"].append("%s: honest state note missing" % key)
        if not note_expected and note is not None:
            result["failures"].append("%s: unexpected state note" % key)
        _state(page, result, "emergency_" + key)
        _shot(page, name + "-emergency-" + key)
    FIXTURE["emergency"] = None

    # Server error on the overview: no switch section, no fake "working".
    FIXTURE["admin_error"] = True
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=15000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-error]", timeout=15000)
    _state(page, result, "emergency_server_error")
    _shot(page, name + "-emergency-server-error")
    if page.query_selector("[data-shop-admin-emergency]"):
        result["failures"].append(
            "server error: emergency switch rendered without data")
    FIXTURE["admin_error"] = False


DEEP_DONE = [False]


def _scenario_scope_switch(page, result, name):
    """A chat switch must not present the old chat's emergency switch as new."""
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-tab='actions']", timeout=15000)
    page.click("[data-shop-admin-tab='actions']")
    page.wait_for_selector("[data-shop-admin-emergency]", timeout=15000)
    page.wait_for_timeout(250)
    # Hold only the second chat's overview response so the transient state is
    # observable, then release it and verify the new chat's state arrives.
    page.evaluate(
        """() => {
          const real = window.fetch;
          window.__releaseOverview = null;
          window.fetch = function(input, init) {
            init = init || {};
            const url = (typeof input === 'string') ? input
              : ((input && input.url) || '');
            const headers = init.headers || {};
            const chat = headers['X-Chat-Id'];
            if (url.indexOf('/api/shop/admin/overview') >= 0
                && String(chat) === String(window.__otherChatId)) {
              return new Promise(function(resolve, reject) {
                window.__releaseOverview = function() {
                  real.call(window, input, init).then(resolve, reject);
                };
              });
            }
            return real.call(window, input, init);
          };
        }""")
    page.evaluate(
        "(id) => { window.__otherChatId = id; }",
        OTHER_CHAT)
    page.click(".scope-trigger")
    page.wait_for_selector("#scope-panel")
    clicked = False
    for option in page.query_selector_all("#scope-panel .scope-option"):
        if "Второй чат" in (option.inner_text() or ""):
            option.click()
            clicked = True
            break
    if not clicked:
        result["failures"].append("second chat option missing")
        return
    page.wait_for_function(
        "() => (document.querySelector('.scope-trigger') || {innerText: ''})"
        ".innerText.indexOf('Второй чат') >= 0", timeout=8000)
    page.wait_for_timeout(200)
    text = page.inner_text("[data-shop-admin-emergency]")
    if "ещё не загружено" not in text:
        result["failures"].append(
            "scope switch: old emergency state shown as new chat: %r" % text)
    if "Второй чат" not in text:
        result["failures"].append(
            "scope switch: new scope label missing while loading: %r" % text)
    stop = page.query_selector("[data-shop-admin-stop]")
    resume = page.query_selector("[data-shop-admin-resume]")
    if stop is not None and not stop.is_disabled():
        result["failures"].append("scope switch: stale stop is enabled")
    if resume is not None and not resume.is_disabled():
        result["failures"].append("scope switch: stale resume is enabled")
    _state(page, result, "scope_switch_pending")
    _shot(page, name + "-emergency-scope-pending")
    page.evaluate("() => { if (window.__releaseOverview) "
                  "window.__releaseOverview(); }")
    page.wait_for_timeout(800)
    text = page.inner_text("[data-shop-admin-emergency]")
    if "работает" not in text:
        result["failures"].append(
            "scope switch: fresh chat state did not arrive: %r" % text)
    if "Второй чат" not in text:
        result["failures"].append(
            "scope switch: fresh scope label missing: %r" % text)
    _state(page, result, "scope_switch_loaded")
    _shot(page, name + "-emergency-scope-loaded")


def _deep_admin_roundtrip(page, result, name):
    """Save/reopen/reload for a tier price and the menu waits."""
    page.click("[data-shop-admin-tab='products']")
    page.wait_for_selector("[data-shop-admin-product='personality']")
    page.click("[data-shop-admin-product='personality'] .shop-table__actions button")
    page.wait_for_selector("[data-shop-admin-editor]")
    page.wait_for_timeout(300)
    price_inputs = page.query_selector_all(
        "[data-shop-tier-row] [data-shop-tier-price]")
    if not price_inputs:
        result["failures"].append("tier price input missing")
        return
    price_inputs[0].fill("-5")
    page.wait_for_timeout(150)
    page.click("[data-shop-admin-save]")
    page.wait_for_timeout(250)
    _state(page, result, "admin_invalid")
    if not page.query_selector(".shop-field__error"):
        result["failures"].append(
            "negative tier price shows no inline error")
    if not page.query_selector("[data-shop-admin-editor]"):
        result["failures"].append(
            "editor closed despite an invalid tier price")
    price_inputs = page.query_selector_all(
        "[data-shop-tier-row] [data-shop-tier-price]")
    price_inputs[0].fill("12")
    page.wait_for_timeout(200)
    page.click("[data-shop-admin-save]")
    page.wait_for_function(
        "() => !!document.querySelector('[data-shop-admin-notice]')",
        timeout=15000)
    _state(page, result, "admin_saved")
    _shot(page, name + "-admin-saved")
    if page.query_selector("[data-shop-admin-editor]"):
        result["failures"].append("editor did not close after save")
    page.reload(wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=15000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-product='personality']")
    page.wait_for_timeout(400)
    _state(page, result, "admin_reloaded")
    _shot(page, name + "-admin-reloaded")
    row = page.inner_text("[data-shop-admin-product='personality']")
    if "12" not in row:
        result["failures"].append(
            "saved 12 Stars did not survive reload: %r" % row[:160])

    page.click("[data-shop-admin-tab='settings']")
    page.wait_for_selector("[data-shop-menu-behavior]")
    page.wait_for_timeout(400)
    wait_input = page.query_selector("[data-shop-menu-tier-wait]")
    if wait_input is None:
        result["failures"].append("menu tier wait input missing")
    else:
        wait_input.fill("45")
        page.click("[data-shop-menu-save]")
        page.wait_for_function(
            "() => !!document.querySelector('[data-shop-menu-notice]')",
            timeout=15000)
        _state(page, result, "menu_saved")
        page.reload(wait_until="load")
        page.wait_for_selector("[data-shop-page]", timeout=15000)
        page.click("[data-shop-admin-open]")
        page.wait_for_selector("[data-shop-admin-tab='settings']")
        page.click("[data-shop-admin-tab='settings']")
        page.wait_for_selector("[data-shop-menu-behavior]")
        page.wait_for_timeout(400)
        value = page.input_value("[data-shop-menu-tier-wait]")
        _state(page, result, "menu_reloaded")
        _shot(page, name + "-menu-reloaded")
        if value != "45":
            result["failures"].append(
                "menu tier wait after reload is %r, expected 45" % value)

    # Scope switch: the same settings screen must show the global area.
    page.click(".scope-trigger")
    page.wait_for_selector("#scope-panel")
    clicked = False
    for option in page.query_selector_all("#scope-panel .scope-option"):
        if "Весь бот" in (option.inner_text() or ""):
            option.click()
            clicked = True
            break
    if not clicked:
        result["failures"].append("global scope option missing")
        return
    page.wait_for_timeout(700)
    _state(page, result, "global_scope")
    _shot(page, name + "-global-scope")
    scope_text = page.inner_text("[data-shop-menu-scope]")
    if "Весь бот" not in scope_text:
        result["failures"].append(
            "scope switch did not render global area: %r" % scope_text)
    if page.query_selector("[data-shop-menu-readonly]"):
        result["failures"].append(
            "global scope wrongly rendered read-only for a global admin")


VIEWPORTS = (
    ("desktop-1440", 1440, 900, False),
    ("desktop-1280", 1280, 800, False),
    ("narrow-1024", 1024, 768, False),
    ("mobile-390", 390, 844, True),
    ("mobile-320", 320, 700, True),
    ("landscape-844", 844, 390, True),
)


def main():
    if "--serve" in sys.argv:
        httpd = _start_server()
        print("serving http://127.0.0.1:%d/web/index.html#/shop" % PORT,
              flush=True)
        try:
            threading.Event().wait()
        finally:
            httpd.shutdown()
        return 0

    from playwright.sync_api import sync_playwright

    httpd = _start_server()
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                for name, width, height, mobile in VIEWPORTS:
                    if os.environ.get("SV_ONLY") and name != os.environ["SV_ONLY"]:
                        continue
                    for scenario in (_scenario_storefront, _scenario_admin):
                        results.append(_run(browser, name + "-" + scenario.__name__.replace("_scenario_", ""),
                                            width, height, mobile, scenario))
                    if name in ("desktop-1280", "mobile-390"):
                        results.append(_run(browser, name + "-states",
                                            width, height, mobile, _scenario_states))
                        results.append(_run(browser, name + "-emergency",
                                            width, height, mobile,
                                            _scenario_emergency))
                        results.append(_run(browser, name + "-scope-switch",
                                            width, height, mobile,
                                            _scenario_scope_switch))
            finally:
                browser.close()
    finally:
        httpd.shutdown()
    report = {"candidate": os.environ.get("SHOP_VISUAL_CANDIDATE"),
              "results": results}
    with open(os.path.join(OUT, "rendered.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    fails = sum(len(r["failures"]) for r in results)
    print("scenes:", len(results), "failures:", fails)
    for r in results:
        if r["failures"]:
            print(r["viewport"], r["failures"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
